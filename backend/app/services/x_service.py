"""X 监控服务(P3 完整实现)。

Pipeline: 抓取 → 去重 → 分类(17类)→ 情绪分析 → 来源评分 → 事件检测 → DCF 影响分析。
数据诚实原则:
  - 使用 MockXProvider 时,所有帖子标记 is_demo=True,并显式提示演示数据。
  - 配置官方 X API(Bearer Token)时才返回真实帖子。
  - AI/规则摘要均标注来源(ai_summary + ai_configured),不伪装为人工分析。
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.ai.parse_json import parse_llm_json_object
from app.ai.registry import get_llm_provider
from app.config import settings
from app.providers.registry import get_x_provider
from app.services import cache
from app.x_analyze import analyze_post, analyze_sentiment, classify_topic, source_score


def _load_posts(ticker: str, limit: int = 50) -> Dict[str, Any]:
    """从 X/Social provider 拉取原始帖子,并做去重。

    结果走统一缓存层(内存+磁盘+Redis),避免前端多个面板
    (摘要/事件/影响)同时刷新时重复抓取社交源。
    """
    key = f"x_posts:{ticker.upper()}:{limit}"
    good_key = f"x_last_good:{ticker.upper()}:{limit}"
    hit = cache.get(key)
    if hit is not None:
        return hit

    provider = get_x_provider()
    configured = provider.is_configured()
    # X API 需要官方查询语法; NewsAPI 直接搜索 ticker; mock 用 ticker 匹配演示库
    if provider.name == "x_api":
        query = f"${ticker} OR {ticker} OR {ticker.upper()} lang:en"
    elif provider.name == "newsapi":
        query = ticker
    else:
        query = ticker
    try:
        raw = provider.get_recent_posts(query=query, max_results=min(limit, 30))
    except Exception:
        raw = []

    # 去重(按 post id)
    seen = set()
    posts: List[Dict[str, Any]] = []
    for p in raw:
        pid = p.get("id")
        if pid in seen:
            continue
        seen.add(pid)
        posts.append(p)

    result = {
        "configured": configured,
        "is_demo": not configured,
        "data_available": len(posts) > 0,
        "provider": provider.name,
        "posts": posts,
        "stale": False,
        "as_of": datetime.now(timezone.utc).isoformat(),
    }

    if not posts:
        # 所有社交源暂时不可达(限流/超时)时,回退到上次成功抓取的快照。
        # 必须明确标注为过期数据,绝不伪装成实时抓取。
        stale = cache.get(good_key)
        if stale:
            stale = dict(stale)
            stale["stale"] = True
            return stale
        return result  # 失败不写缓存,下次请求继续重试

    cache.set(key, result, settings.cache_ttl_x)
    cache.set(good_key, result, 7 * 24 * 3600)  # 兜底快照保留 7 天
    return result


def get_posts(ticker: str, limit: int = 50) -> Dict[str, Any]:
    """拉取并完整分析 X 帖子,返回分析结果。"""
    loaded = _load_posts(ticker, limit)
    if not loaded["data_available"]:
        return {
            "configured": loaded["configured"],
            "is_demo": loaded["is_demo"],
            "data_available": False,
            "message": "暂无匹配的 X 帖子",
            "posts": [],
            "provider": loaded["provider"],
            "stale": loaded.get("stale", False),
            "as_of": loaded.get("as_of"),
        }

    analyzed = []
    for p in loaded["posts"]:
        base = {
            "id": p.get("id"),
            "text": p.get("text", ""),
            "created_at": p.get("created_at"),
            "url": p.get("url"),
            "public_metrics": p.get("public_metrics"),
            "author": p.get("author"),
            "is_demo": p.get("is_demo", False),
        }
        res = analyze_post(p)
        base.update(res)
        # 对齐前端展示字段(XPostsPanel 期望 confidence/topics/engagement)
        base["confidence"] = round(float(res.get("sentiment_score", 0.0) or 0.0), 2)
        base["topics"] = [res["topic_label"]] if res.get("topic") else []
        pm = p.get("public_metrics") or {}
        base["engagement"] = {
            "likes": pm.get("like_count") or 0,
            "replies": pm.get("reply_count") or 0,
            "retweets": pm.get("retweet_count") or 0,
        }
        analyzed.append(base)

    # 按来源评分排序(可信度优先),再按时间
    analyzed.sort(key=lambda p: (p["source_score"], str(p.get("created_at") or "")), reverse=True)

    return {
        "configured": loaded["configured"],
        "is_demo": loaded["is_demo"],
        "data_available": True,
        "provider": loaded["provider"],
        "posts": analyzed,
        "stale": loaded.get("stale", False),
        "as_of": loaded.get("as_of"),
    }


def _aggregate(posts: List[Dict[str, Any]]) -> Dict[str, Any]:
    """聚合情绪分布与主题分布。"""
    sentiment = {"positive": 0, "neutral": 0, "negative": 0}
    topics: Dict[str, int] = {}
    for p in posts:
        s = p.get("sentiment", "neutral")
        sentiment[s] = sentiment.get(s, 0) + 1
        t = p.get("topic", "sentiment")
        topics[t] = topics.get(t, 0) + 1
    top_topics = sorted(topics.items(), key=lambda x: x[1], reverse=True)[:8]
    total = len(posts) or 1
    return {
        "sentiment_dist": sentiment,
        "sentiment_percent": {k: round(v / total * 100, 1) for k, v in sentiment.items()},
        "top_topics": [{"topic": k, "count": v, "label": _topic_label(k)} for k, v in top_topics],
        "total_posts": len(posts),
    }


def _topic_label(topic: str) -> str:
    from app.x_analyze import TOPIC_LABELS
    return TOPIC_LABELS.get(topic, topic)


def _rule_summary(posts: List[Dict[str, Any]], agg: Dict[str, Any]) -> str:
    """规则摘要(LLM 未配置时使用),明确为自动生成。"""
    top = agg["top_topics"]
    top_str = "、".join(f"{t['label']}({t['count']})" for t in top[:3]) if top else "无"
    pos = agg["sentiment_percent"].get("positive", 0)
    neg = agg["sentiment_percent"].get("negative", 0)
    high_score = [p for p in posts if p.get("source_score", 0) >= 80]
    events = [p for p in posts if p.get("event")]
    summary = (
        f"自动摘要:共 {agg['total_posts']} 条帖子,情绪偏"
        f"{'积极' if pos > neg else '消极' if neg > pos else '中性'}"
        f"(正面{pos}% / 负面{neg}%)。热门主题:{top_str}。"
    )
    if high_score:
        summary += f" 高可信度来源({len(high_score)}条,评分≥80)观点优先。"
    if events:
        summary += f" 检测到潜在重要事件 {len(events)} 条。"
    summary += " (由规则引擎自动生成,LLM 未配置)"
    return summary


def get_summary(ticker: str) -> Dict[str, Any]:
    """X 周期摘要 + What Changed + 叙事 vs 现实。"""
    data = get_posts(ticker)
    if not data["data_available"]:
        return {
            "configured": data["configured"],
            "is_demo": data["is_demo"],
            "data_available": False,
            "message": "数据不可用",
            "stale": data.get("stale", False),
            "as_of": data.get("as_of"),
        }

    posts = data["posts"]
    agg = _aggregate(posts)
    provider = get_llm_provider()

    summary_text = None
    ai_configured = False
    if not provider.name.startswith("mock"):
        # 尝试 LLM 摘要
        try:
            sample = "\n".join(
                f"- [{p.get('source_score')}] ({p.get('sentiment')}) {p.get('text')[:200]}"
                for p in posts[:30]
            )
            sys = (
                "You are an X-monitoring summarizer. Summarize the X discussion based ONLY on the posts. "
                "Return JSON: {\"what_changed\": \"...\", \"sentiment_summary\": \"...\", "
                "\"narrative_vs_reality\": \"...\", \"data_unavailable_fields\": [...]}. "
                "Never fabricate. If narrative vs financial reality cannot be determined, say 'Data unavailable.'"
            )
            usr = f"Ticker: {ticker}\nPosts:\n{sample}"
            parsed, err = parse_llm_json_object(provider.complete_json(sys, usr))
            if err or not parsed:
                raise ValueError(err or "LLM summary JSON was not an object")
            summary_text = parsed.get("what_changed") or parsed.get("sentiment_summary")
            narrative = parsed.get("narrative_vs_reality", "Data unavailable.")
            ai_configured = True
        except Exception:
            summary_text = None

    if summary_text is None:
        summary_text = _rule_summary(posts, agg)
        narrative = "数据不可用(LLM 未配置,无法生成叙事 vs 现实对比)"

    # 过期快照:必须明确标注,避免被误认为是实时抓取的数据
    if data.get("stale"):
        as_of = data.get("as_of") or "未知时间"
        summary_text = (
            f"[数据非实时] 当前社交数据源暂不可达,以下为上次成功抓取的结果"
            f"(抓取时间 {as_of}):{summary_text}"
        )

    return {
        "configured": data["configured"],
        "is_demo": data["is_demo"],
        "data_available": True,
        "provider": data["provider"],
        "summary": summary_text,
        "narrative_vs_reality": narrative if ai_configured else "Data unavailable(LLM 未配置)",
        "ai_configured": ai_configured,
        "what_changed": summary_text,
        "aggregate": agg,
        "stale": data.get("stale", False),
        "as_of": data.get("as_of"),
    }


def get_events(ticker: str) -> Dict[str, Any]:
    """返回检测到的重要事件列表(按 Materiality 排序)。"""
    data = get_posts(ticker)
    if not data["data_available"]:
        return {"configured": data["configured"], "is_demo": data["is_demo"], "data_available": False, "events": []}

    order = {"high": 0, "medium": 1, "low": 2}
    events = []
    for p in data["posts"]:
        ev = p.get("event")
        if ev:
            events.append({
                "event_type": ev["event_type"],
                "materiality": ev["materiality"],
                "confidence": ev.get("confidence", 0.5),
                "title": _event_title(ev["event_type"]),
                "post_id": p.get("id"),
                "text": p.get("text", "")[:200],
                "source_score": p.get("source_score", 0),
                "posted_at": p.get("created_at"),
            })
    events.sort(key=lambda e: (order.get(e["materiality"], 2), e["source_score"]), reverse=True)
    return {"configured": data["configured"], "is_demo": data["is_demo"], "data_available": True, "events": events}


def _event_title(event_type: str) -> str:
    from app.x_analyze import TOPIC_LABELS
    return f"{TOPIC_LABELS.get(event_type, event_type)}相关讨论"


def get_dcf_impacts(ticker: str) -> Dict[str, Any]:
    """返回所有带 DCF Impact 建议的帖子。"""
    data = get_posts(ticker)
    if not data["data_available"]:
        return {"configured": data["configured"], "is_demo": data["is_demo"], "data_available": False, "impacts": []}

    impacts = []
    for p in data["posts"]:
        imp = p.get("dcf_impact")
        if imp:
            impacts.append({
                "post_id": p.get("id"),
                "text": p.get("text", "")[:200],
                "source_score": p.get("source_score", 0),
                "impact": imp,
            })
    impacts.sort(key=lambda x: x["source_score"], reverse=True)
    return {"configured": data["configured"], "is_demo": data["is_demo"], "data_available": True, "impacts": impacts}


def apply_impact(ticker: str, impact: Dict[str, Any]) -> Dict[str, Any]:
    """将 DCF 影响建议应用到 DCF 假设(用户 Apply)。

    仅记录用户确认的动作与最终假设变化,不修改外部数据。
    """
    assumptions = impact.get("assumptions", [])
    return {
        "applied": True,
        "ticker": ticker,
        "assumptions": assumptions,
        "message": f"已应用 {len(assumptions)} 项 DCF 假设建议(用户 Apply)。",
    }
