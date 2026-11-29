"""宏观/市场新闻 API。

从 NewsAPI 拉取真实宏观新闻(经济/股票市场/美联储/通胀等),
前端 News 页面用作 "宏观要闻" 模块。
"""
from __future__ import annotations

import hashlib
import time
import urllib.parse
from typing import Any, Dict, List, Optional

import httpx
from fastapi import APIRouter, Query

from app.config import settings
from app.services import cache
from app.services.stock_news_service import _date, plain_text
from app.utils import safe_xml

router = APIRouter(prefix="/news", tags=["news"])

_CACHE_TTL = 60  # 1 分钟缓存

_BASE = "https://newsapi.org/v2/everything"

# 宏观关键词组合(英文)
_DEFAULT_QUERY = "(stock market OR economy OR fed OR inflation OR federal reserve OR treasury OR earnings OR AI OR semiconductors) AND (market OR stocks OR economy)"


def _classify(text: str) -> str:
    """根据标题/正文简单分类,用于前端标签。"""
    t = (text or "").lower()
    if any(k in t for k in ("fed", "federal reserve", "powell", "rate", "inflation", "cpi", "fomc")):
        return "宏观"
    if any(k in t for k in ("semiconductor", "chip", "nvidia", "tsmc", "amd", "ai ")):
        return "行业"
    if any(k in t for k in ("nasdaq", "s&p", "dow", "market", "wall street", "rally", "selloff")):
        return "市场"
    return "财经"


def _fetch_newsapi(query: str, page_size: int) -> List[Dict[str, Any]]:
    if not settings.newsapi_key:
        return []
    params = {
        "q": query,
        "language": "en",
        "sortBy": "publishedAt",
        "pageSize": min(max(page_size, 1), 30),
        "apiKey": settings.newsapi_key,
    }
    try:
        with httpx.Client(timeout=6) as client:
            resp = client.get(_BASE, params=params)
    except httpx.HTTPError:
        return []
    if resp.status_code != 200:
        return []
    try:
        body = resp.json() or {}
    except ValueError:
        return []
    if body.get("status") != "ok":
        return []
    out = []
    for a in body.get("articles", []) or []:
        title = (a.get("title") or "").strip()
        if not title or title.lower() == "[removed]":
            continue
        source = (a.get("source") or {}).get("name") or "NewsAPI"
        desc = (a.get("description") or "").strip()
        out.append({
            "id": a.get("url") or title,
            "title": title,
            "summary": desc,
            "source": source,
            "url": a.get("url"),
            "image": a.get("urlToImage"),
            "published_at": a.get("publishedAt"),
            "tag": _classify(title + " " + desc),
            "is_real": True,
        })
    return out


def _fetch_google_news(query: str, page_size: int) -> List[Dict[str, Any]]:
    """Free RSS fallback used when NewsAPI is not configured or unavailable."""
    rss_url = "https://news.google.com/rss/search?" + urllib.parse.urlencode({
        "q": query + " when:7d", "hl": "en-US", "gl": "US", "ceid": "US:en",
    })
    try:
        response = httpx.get(rss_url, headers={"User-Agent": "Bread-terminal/1.0"}, timeout=6.0)
        response.raise_for_status()
        root = safe_xml.fromstring(response.content)
    except Exception:
        return []
    out = []
    for node in root.findall("./channel/item")[:100]:
        title = plain_text(node.findtext("title"))
        link = (node.findtext("link") or "").strip()
        stamp = _date(node.findtext("pubDate"))
        if not title or not link.startswith("https://") or stamp is None:
            continue
        summary = ""
        source_node = node.find("source")
        source = (source_node.text or "Google News") if source_node is not None else "Google News"
        out.append({
            "id": hashlib.sha256(link.encode()).hexdigest()[:20],
            "title": title,
            "summary": summary,
            "source": source,
            "url": link,
            "image": None,
            "published_at": stamp.isoformat(),
            "tag": _classify(title + " " + summary),
            "is_real": True,
        })
    return sorted(out, key=lambda item: item["published_at"], reverse=True)[:page_size]


def _news_cache_key(query: str) -> str:
    digest = hashlib.sha256(query.encode("utf-8")).hexdigest()
    return f"news:macro:{digest}"


def _load_macro_payload(query: str) -> Dict[str, Any]:
    now = time.time()
    provider = "newsapi"
    items = _fetch_newsapi(query, 30)
    if not items:
        provider = "google_news_rss"
        items = _fetch_google_news(query, 30)
    return {
        "items": items,
        "data_available": len(items) > 0,
        "is_real": len(items) > 0,
        "newsapi_configured": bool(settings.newsapi_key),
        "provider": provider if items else None,
        "message": None if items else "暂无匹配宏观新闻，稍后可重试",
        "retrieved_at": now,
        "query": query,
    }


@router.get("/macro")
def get_macro_news(
    q: Optional[str] = Query(None, description="自定义搜索 query"),
    limit: int = Query(9, ge=1, le=30),
    refresh: bool = False,
):
    """返回宏观/经济/市场相关的真实新闻列表。"""
    query = q or _DEFAULT_QUERY
    cache_key = _news_cache_key(query)
    cached = None if refresh else cache.get(cache_key)
    if cached is not None:
        items = list(cached.get("items") or [])[:limit]
        return {**cached, "items": items, "cached": True}
    payload = _load_macro_payload(query)
    cache.set(cache_key, payload, _CACHE_TTL)
    return {**payload, "items": list(payload.get("items") or [])[:limit]}
