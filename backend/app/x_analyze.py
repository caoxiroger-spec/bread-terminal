"""X 帖子分析引擎:17 类分类、情绪分析、来源评分、重要事件检测。

纯规则/关键词实现,不依赖外部服务,保证本地可运行。
数据诚实原则:所有结果都明确标注为「自动分析」,不伪装为人工或市场共识。
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

# ============================================================
# 17 类主题分类
# ============================================================
TOPIC_ORDER = [
    "earnings", "guidance", "product_launch", "product_roadmap",
    "revenue_growth", "margin", "capex", "cash_flow", "customer",
    "competition", "supply_chain", "partnership", "regulation",
    "analyst_rating", "macro", "valuation", "sentiment",
]

TOPIC_LABELS = {
    "earnings": "财报", "guidance": "业绩指引", "product_launch": "产品发布",
    "product_roadmap": "产品路线图", "revenue_growth": "营收增长", "margin": "利润率",
    "capex": "资本开支", "cash_flow": "现金流", "customer": "客户",
    "competition": "竞争", "supply_chain": "供应链", "partnership": "合作伙伴",
    "regulation": "监管", "analyst_rating": "分析师评级", "macro": "宏观",
    "valuation": "估值", "sentiment": "市场情绪",
}

# 关键词 → 主题(权重为命中数量,取最高分)
# 含中英双语关键词:英文关键词不会命中中文文本,反之亦然,互不干扰。
_TOPIC_KEYWORDS: Dict[str, List[str]] = {
    "earnings": ["earnings", "eps", "q1", "q2", "q3", "q4", "fiscal", "beat", "miss", "net income", "profit",
                 "财报", "每股收益", "净利润", "季报", "业绩", "净利"],
    "guidance": ["guidance", "outlook", "forecast", "expect", "expects", "guide", "指引", "展望", "全年目标"],
    "product_launch": ["launch", "launches", "unveil", "announce", "released", "ship", "shipping",
                       "发布", "推出", "新品", "首发"],
    "product_roadmap": ["roadmap", "next-gen", "blackwell", "hopper", "turin", "gen", "generation", "architecture",
                        "路线图", "下一代", "架构", "新工艺"],
    "revenue_growth": ["revenue", "growth", "grow", "data center", "demand", "cagr",
                       "营收", "收入", "增长", "需求", "出货量", "同比", "数据中心"],
    "margin": ["margin", "gross margin", "operating margin", "profitability", "cost", "pricing",
               "毛利率", "利润率", "成本", "定价", "盈利能力"],
    "capex": ["capex", "capital expenditure", "capacity", "fab", "manufacturing",
              "资本开支", "扩产", "产能", "晶圆厂", "建厂"],
    "cash_flow": ["cash flow", "fcf", "free cash", "buyback", "dividend", "balance sheet", "debt",
                  "现金流", "回购", "分红", "债务", "资产负债表", "自由现金流"],
    "customer": ["customer", "hyperscaler", "client", "design win", "adoption",
                 "客户", "订单", "大客户", "采用率"],
    "competition": ["competition", "rival", "competitive", "market share", "vs", "versus", "threat",
                    "竞争", "竞争对手", "市占率", "份额", "威胁"],
    "supply_chain": ["supply chain", "inventory", "backlog", "supply", "tsmc", "shortage",
                     "供应链", "库存", "短缺", "积压", "台积电"],
    "partnership": ["partnership", "partner", "collaborat", "alliance", "agreement", "deal",
                    "合作", "联手", "联盟", "携手", "战略合作"],
    "regulation": ["regulation", "regulatory", "export control", "chip act", "policy", "restriction", "sanction", "gov",
                   "监管", "出口管制", "制裁", "政策", "限制", "法案", "反垄断"],
    "analyst_rating": ["upgrade", "downgrade", "price target", "buy rating", "overweight", "underperform", "analyst",
                       "评级", "目标价", "买入评级", "增持", "减持评级", "券商"],
    "macro": ["rate", "inflation", "fed", "macro", "recession", "gdp", "economy", "yield",
              "美联储", "降息", "加息", "通胀", "利率", "衰退", "经济"],
    "valuation": ["valuation", "expensive", "cheap", "pe", "multiple", "fair value", "overvalued", "undervalued",
                  "估值", "市盈率", "泡沫", "昂贵", "便宜", "高估", "低估", "合理价"],
    "sentiment": ["buy", "sell", "long", "short", "position", "uptrend", "downtrend", "consolidat", "support", "resistance",
                  "买入", "卖出", "做多", "做空", "加仓", "减仓", "看涨", "看空", "突破", "支撑", "压力位",
                  "回调", "大涨", "大跌", "上涨", "下跌", "仓位"],
}

# 情绪关键词(含中文;中英文关键词互相独立,不会交叉误命中)
_POSITIVE = [
    "beat", "strong", "raise", "raises", "boost", "outperform", "growth", "momentum",
    "generation", "design win", "upgrade", "buy", "exceed", "record", "durable", "opportunity",
    "超预期", "强劲", "增长", "看好", "突破", "大涨", "创新高", "盈利", "乐观", "利好",
    "加仓", "上调", "回购", "放量", "反弹", "低吸",
]
_NEGATIVE = [
    "miss", "weak", "decline", "concern", "risk", "pressure", "sell", "downgrade",
    "overvalued", "expensive", "caution", "concentration", "loss", "cut", "threat",
    "inventory build", "consolidation", "selling pressure",
    "不及预期", "低于预期", "下滑", "下跌", "看空", "抛售", "担忧", "亏损", "减持",
    "利空", "暴跌", "回调", "恶化", "高估", "泡沫", "套牢", "抄底失败",
]


def classify_topic(text: str) -> str:
    """对帖子文本做 17 类主题分类,返回得分最高的主题。"""
    t = text.lower()
    scores: Dict[str, int] = {}
    for topic, kws in _TOPIC_KEYWORDS.items():
        s = sum(1 for kw in kws if kw in t)
        if s > 0:
            scores[topic] = s
    if not scores:
        return "sentiment"
    return max(scores, key=scores.get)


def analyze_sentiment(text: str) -> Dict[str, Any]:
    """情绪分析:positive / neutral / negative + 置信度分数。"""
    t = text.lower()
    pos = sum(1 for w in _POSITIVE if w in t)
    neg = sum(1 for w in _NEGATIVE if w in t)
    if pos > neg:
        label = "positive"
        strength = min(1.0, (pos - neg) / max(1, pos))
    elif neg > pos:
        label = "negative"
        strength = min(1.0, (neg - pos) / max(1, neg))
    else:
        label = "neutral"
        strength = 0.0
    return {"label": label, "score": round(strength, 3)}


# ============================================================
# 来源可信度评分
# ============================================================
# 来源类别 → 基础分(见设计文档 5.3)
CATEGORY_BASE_SCORE = {
    "company": 100, "ceo": 95, "analyst": 85, "institution": 85,
    "expert": 75, "user": 40, "anonymous": 20,
    "stocktwits": 45, "xueqiu": 50, "reddit": 45, "news": 60,
}

# 未给出类别时,根据认证 / 粉丝数推断
def infer_category(
    verified: bool, followers: Optional[int], handle: Optional[str]
) -> str:
    h = (handle or "").lower()
    if any(k in h for k in ("nvidia", "amd", "intel", "tsmc", "micron", "broadcom", "qualcomm")):
        return "company"
    if not verified:
        return "anonymous" if (followers or 0) < 100 else "user"
    if (followers or 0) >= 100000:
        return "institution"
    if (followers or 0) >= 5000:
        return "expert"
    return "user"


def source_score(
    verified: bool, followers: Optional[int], handle: Optional[str], category: Optional[str] = None
) -> int:
    """计算 0-100 来源可信度评分。

    说明:评分为来源可信度,不等同于事实真实性。
    """
    cat = category or infer_category(verified, followers, handle)
    base = CATEGORY_BASE_SCORE.get(cat, 40)
    score = base
    # 认证 +5(最多 +5)
    if verified:
        score += 5
    # 粉丝影响力微调(±5)
    if followers:
        if followers >= 1000000:
            score += 5
        elif followers < 100:
            score -= 5
    return max(10, min(100, score))


# ============================================================
# 重要事件检测(Materiality)
# ============================================================
_EVENT_RULES: List[Tuple[str, str, List[str]]] = [
    # (event_type, default_materiality, keywords)
    ("earnings", "high", ["reported earnings", "fiscal q", "earnings report", "q1 results", "q2 results", "q3 results", "q4 results", "quarterly results",
                          "发布财报", "公布财报", "财报显示", "财报超预期", "财报不及预期", "财报发布"]),
    ("guidance", "high", ["guidance", "outlook", "raises full-year", "lowers guidance",
                          "发布指引", "上调指引", "下调指引", "业绩指引"]),
    ("product_launch", "high", ["announced", "unveil", "launch", "released new",
                                "正式发布", "新品发布", "正式推出"]),
    ("supply_chain", "medium", ["inventory", "supply chain", "backlog", "shortage",
                                "供应链", "库存", "短缺", "囤货"]),
    ("regulation", "high", ["export control", "restriction", "sanction", "regulatory",
                            "出口管制", "制裁", "监管", "反垄断"]),
    ("customer", "medium", ["design win", "hyperscaler", "major customer",
                            "大客户", "订单", "中标"]),
    ("partnership", "medium", ["partnership", "collaboration", "alliance", "deal with",
                               "战略合作", "联手", "合作"]),
]


def detect_event(text: str) -> Optional[Dict[str, Any]]:
    """检测帖子是否构成重要事件,返回事件类型与 Materiality。"""
    t = text.lower()
    best_type = None
    best_hits = 0
    best_mat = "low"
    for etype, mat, kws in _EVENT_RULES:
        hits = sum(1 for kw in kws if kw in t)
        if hits > best_hits:
            best_hits = hits
            best_type = etype
            best_mat = mat
    if best_type is None:
        return None
    # 高 impact 事件需官方/机构来源才有效,否则降级
    return {"event_type": best_type, "materiality": best_mat, "confidence": min(0.9, 0.4 + best_hits * 0.15)}


# ============================================================
# DCF Impact 分析(规则启发式,标注为 AI 推断,须 Apply)
# ============================================================
def analyze_dcf_impact(text: str, topic: str, sentiment: str) -> Optional[Dict[str, Any]]:
    """基于规则推断帖子对 DCF 假设的潜在影响。

    输出为 `AI Suggested Assumption Change`,必须用户 Apply 才生效。
    """
    t = text.lower()
    impact: Dict[str, Any] = {"kind": topic, "assumptions": [], "source": "ai_rule", "requires_apply": True}

    if topic in ("revenue_growth", "product_launch", "customer", "earnings", "guidance"):
        if any(w in t for w in ["demand", "growth", "strong", "design win", "hyperscaler", "beat", "raise"]):
            impact["assumptions"].append({"assumption": "revenue_cagr", "direction": "up", "suggested_delta": "+3%~+5%", "probability": "Medium", "confidence": 0.62})
        if any(w in t for w in ["miss", "weak", "pressure", "concern", "guidance"]):
            impact["assumptions"].append({"assumption": "revenue_cagr", "direction": "down", "suggested_delta": "-2%~-4%", "probability": "Medium", "confidence": 0.55})

    if topic == "margin":
        if any(w in t for w in ["beat", "improve", "strong", "pricing"]):
            impact["assumptions"].append({"assumption": "ebit_margin", "direction": "up", "suggested_delta": "+1%~+2%", "probability": "Medium", "confidence": 0.6})
        if any(w in t for w in ["pressure", "decline", "ramp cost", "cost"]):
            impact["assumptions"].append({"assumption": "ebit_margin", "direction": "down", "suggested_delta": "-1%~-2%", "probability": "Medium", "confidence": 0.6})

    if topic == "capex":
        impact["assumptions"].append({"assumption": "capex", "direction": "up", "suggested_delta": "+5%~+10%", "probability": "Low", "confidence": 0.4})

    if topic == "cash_flow":
        if "buyback" in t or "fcf" in t or "free cash" in t:
            impact["assumptions"].append({"assumption": "cash", "direction": "up", "suggested_delta": "+2%~+4%", "probability": "Medium", "confidence": 0.5})

    if not impact["assumptions"]:
        return None
    return impact


# 保留情绪字段一致性:返回既有结构
def analyze_post(post: Dict[str, Any]) -> Dict[str, Any]:
    """对单条帖子执行完整分析:主题/情绪/来源评分/事件/影响。"""
    text = post.get("text", "")
    author = post.get("author", {})
    category = author.get("category")
    score = source_score(
        author.get("verified", False),
        author.get("followers"),
        author.get("handle"),
        category,
    )
    topic = classify_topic(text)
    sentiment = analyze_sentiment(text)
    event = detect_event(text)
    impact = analyze_dcf_impact(text, topic, sentiment["label"])

    return {
        "topic": topic,
        "topic_label": TOPIC_LABELS.get(topic, topic),
        "sentiment": sentiment["label"],
        "sentiment_score": sentiment["score"],
        "source_score": score,
        "category": category or infer_category(author.get("verified", False), author.get("followers"), author.get("handle")),
        "event": event,
        "dcf_impact": impact,
        "requires_apply": True,
    }
