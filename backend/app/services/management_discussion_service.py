"""Management discussion feed assembled from free, attributable sources."""
from __future__ import annotations

import html
import logging
import time
import urllib.parse
from app.utils import safe_xml
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List

import httpx

from app.config import settings
from app.services import guidance_service

log = logging.getLogger(__name__)

_SEC_CIK = {
    "NVDA": "0001045810", "AMD": "0000002488", "AVGO": "0001730168", "MU": "0000723125",
    "TSM": "0001046179", "AAPL": "0000320193", "MSFT": "0000789019", "GOOG": "0001652044",
    "GOOGL": "0001652044", "AMZN": "0001018724", "META": "0001326801", "TSLA": "0001318605",
    "ARM": "0001973239", "GLW": "0000024741", "MRVL": "0001835632", "QCOM": "0000804328",
    "INTC": "0000050863", "NFLX": "0001065280", "BRK.B": "0001067983", "BRK_B": "0001067983",
    "PDD": "0001737806",
}

_CACHE: Dict[str, tuple[float, Dict[str, Any]]] = {}
_CACHE_TTL = 600.0


def _news_items(ticker: str, company_name: str) -> List[Dict[str, Any]]:
    query = f'"{company_name or ticker}" ({ticker} OR earnings OR guidance OR CEO OR CFO OR interview)'
    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode({"q": query, "hl": "en-US", "gl": "US", "ceid": "US:en"})
    try:
        response = httpx.get(url, headers={"User-Agent": "Bread-terminal/1.0"}, timeout=5.0)
        response.raise_for_status()
        root = safe_xml.fromstring(response.content)
    except Exception as exc:
        log.debug("Google News RSS failed for %s: %s", ticker, exc)
        return []
    items = []
    for index, node in enumerate(root.findall("./channel/item")[:12]):
        title = (node.findtext("title") or "").strip()
        link = (node.findtext("link") or "").strip()
        if not title or not link:
            continue
        source_node = node.find("source")
        source = (source_node.text or "Google News") if source_node is not None else "Google News"
        items.append({
            "id": f"google_{ticker}_{index}_{hash(link)}",
            "title": html.unescape(title),
            "url": link,
            "kind": "news",
            "source": source.strip(),
            "date": (node.findtext("pubDate") or "").strip(),
            "is_real": True,
        })
    return items


def _sec_items(ticker: str) -> List[Dict[str, Any]]:
    if not settings.sec_enabled:
        return []
    cik = _SEC_CIK.get(ticker.upper())
    if not cik:
        return []
    url = f"https://data.sec.gov/submissions/CIK{cik}.json"
    try:
        response = httpx.get(url, headers={"User-Agent": settings.sec_user_agent}, timeout=6.0)
        response.raise_for_status()
        body = response.json()
        recent = (body.get("filings") or {}).get("recent") or {}
    except Exception as exc:
        log.debug("SEC submissions failed for %s: %s", ticker, exc)
        return []
    forms = {"8-K", "10-K", "10-Q", "6-K", "20-F"}
    output = []
    for i, form in enumerate(recent.get("form", []) or []):
        if form not in forms:
            continue
        accession = str((recent.get("accessionNumber") or [])[i] or "")
        document = str((recent.get("primaryDocument") or [])[i] or "")
        filed = str((recent.get("filingDate") or [])[i] or "")
        if not accession or not document:
            continue
        clean_cik = str(int(cik))
        archive_url = f"https://www.sec.gov/Archives/edgar/data/{clean_cik}/{accession.replace('-', '')}/{document}"
        output.append({
            "id": f"sec_{accession}",
            "title": f"SEC {form} filing",
            "url": archive_url,
            "kind": "filing",
            "source": "SEC EDGAR",
            "date": filed,
            "form": form,
            "is_real": True,
        })
        if len(output) >= 10:
            break
    return output


def get_management_discussion(ticker: str, company_name: str = "") -> Dict[str, Any]:
    ticker = ticker.strip().upper()
    cache_key = f"{ticker}:{company_name}"
    now = time.time()
    cached = _CACHE.get(cache_key)
    if cached and now - cached[0] < _CACHE_TTL:
        return {**cached[1], "cached": True}

    official = guidance_service.get_guidance(ticker, company_name)
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="management") as executor:
        sec_future = executor.submit(_sec_items, ticker)
        news_future = executor.submit(_news_items, ticker, company_name)
        sec_items, news_items = sec_future.result(), news_future.result()
    sections = [
        {
            "key": "management_guidance",
            "title": "管理层预期 / 业绩指引",
            "description": "官方 IR 季报、新闻稿和投资者材料入口；数字以原文披露为准。",
            "items": [*next((s["items"] for s in official["sections"] if s["key"] == "management_guidance"), []), *sec_items[:4]],
        },
        {
            "key": "interviews",
            "title": "管理层访谈 / 电话会",
            "description": "公司 IR 的电话会、演示、视频和访谈检索入口。",
            "items": [
                *[item for section in official["sections"] if section["key"] in {"earnings_calls", "interviews"} for item in section["items"]],
            ],
        },
        {
            "key": "related_news",
            "title": "相关新闻",
            "description": "Google News RSS 免费聚合；点击标题查看原文。",
            "items": news_items,
        },
        {
            "key": "sec_filings",
            "title": "SEC 披露",
            "description": "SEC EDGAR 免费原始披露，适用于有 CIK 映射的公司。",
            "items": sec_items,
        },
    ]
    payload = {
        "ticker": ticker,
        "company_name": company_name,
        "data_available": any(section["items"] for section in sections),
        "is_demo": False,
        "source": "official_ir+sec_edgar+google_news_rss",
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "sources": [
            {"name": "Company IR", "provider": "official_ir", "free": True},
            {"name": "SEC EDGAR", "provider": "sec_edgar", "free": True},
            {"name": "Google News RSS", "provider": "google_news_rss", "free": True},
        ],
        "sections": sections,
    }
    _CACHE[cache_key] = (now, payload)
    return payload
