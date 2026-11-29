"""市场指数 / 行情总览 API。

从 Yahoo Finance 拉取真实指数报价(SP500 / NDX / SOX / VIX),
前端 TopBar 与 Markets 页面用作 ticker 显示。
"""
from __future__ import annotations

import time
from typing import Any, Dict, List

import httpx
from fastapi import APIRouter

from app.services import cache

router = APIRouter(prefix="/market", tags=["market"])

# 指数清单(symbol → 显示名 / 区域)
# 主源:腾讯财经(国内直连快、无需 key);备源:Yahoo Finance
_INDICES = [
    {"symbol": ".INX", "name": "S&P 500", "region": "us", "tencent": "usINX", "yahoo": "^GSPC"},
    {"symbol": ".IXIC", "name": "NASDAQ", "region": "us", "tencent": "usIXIC", "yahoo": "^IXIC"},
    {"symbol": ".DJI", "name": "Dow 30", "region": "us", "tencent": "usDJI", "yahoo": "^DJI"},
    {"symbol": ".VIX", "name": "VIX", "region": "us", "tencent": "usVIX", "yahoo": "^VIX"},
    {"symbol": ".SOX", "name": "SOX Semiconductors", "region": "us", "tencent": "usSOX", "yahoo": "^SOX"},
]

# Yahoo Finance quote endpoint(无需 key,公开接口)
_YAHOO_QUOTE_URL = "https://query1.finance.yahoo.com/v7/finance/quote"
_MARKET_CACHE_KEY = "market:indices"
_CACHE_TTL = 30  # 30 秒缓存


def _fetch_tencent_quotes(symbols: List[str]) -> Dict[str, Dict[str, Any]]:
    """腾讯财经指数接口(主源):GET https://qt.gtimg.cn/q=usINX,usIXIC,...
    返回字段用 ~ 分割:[3]=价格, [32]=涨跌幅%, [31]=涨跌额。
    """
    import re

    if not symbols:
        return {}
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        "Referer": "https://gu.qq.com/",
    }
    try:
        url = "https://qt.gtimg.cn/q=" + ",".join(symbols)
        with httpx.Client(timeout=10) as client:
            resp = client.get(url, headers=headers)
        if resp.status_code != 200:
            return {}
        # 响应为 GBK,但只需 ASCII 字段(代码/数字),用 errors="ignore" 安全解析
        text = resp.content.decode("gbk", errors="ignore")
        out: Dict[str, Dict[str, Any]] = {}
        for line in text.strip().split("\n"):
            m = re.search(r'"(.*)"', line)
            if not m:
                continue
            parts = m.group(1).split("~")
            if len(parts) < 33:
                continue
            code = parts[2]  # 如 .INX
            try:
                price = float(parts[3])
                change_pct = float(parts[32]) if parts[32] not in ("", "-") else None
                change = float(parts[31]) if parts[31] not in ("", "-") else None
            except (ValueError, TypeError):
                continue
            if price <= 0:
                continue
            out[code] = {
                "price": price,
                "previous_close": None,
                "change": change,
                "change_percent": change_pct,
            }
        return out
    except Exception:
        return {}


def _fetch_yahoo_quotes(symbols: List[str]) -> Dict[str, Dict[str, Any]]:
    """调用 Yahoo quote 接口,返回 {symbol: {price, change, changePercent}}。"""
    try:
        params = {"symbols": ",".join(symbols)}
        headers = {"User-Agent": "Mozilla/5.0"}
        with httpx.Client(timeout=10) as client:
            resp = client.get(_YAHOO_QUOTE_URL, params=params, headers=headers)
        if resp.status_code != 200:
            return {}
        body = resp.json() or {}
        results = (body.get("quoteResponse") or {}).get("result") or []
        out = {}
        for r in results:
            sym = r.get("symbol")
            price = r.get("regularMarketPrice")
            prev = r.get("regularMarketPreviousClose") or r.get("chartPreviousClose")
            change = r.get("regularMarketChange")
            change_pct = r.get("regularMarketChangePercent")
            if price is None:
                continue
            out[sym] = {
                "price": float(price),
                "previous_close": float(prev) if prev is not None else None,
                "change": float(change) if change is not None else None,
                "change_percent": float(change_pct) if change_pct is not None else None,
            }
        return out
    except Exception:
        return {}


def _fallback_yf(symbols: List[str]) -> Dict[str, Dict[str, Any]]:
    """Yahoo quote 失败时,尝试 yfinance(本地可能限速)。"""
    try:
        import yfinance as yf
        out = {}
        for s in symbols:
            try:
                info = yf.Ticker(s).fast_info
                price = float(info.get("last_price") or 0)
                prev = float(info.get("previous_close") or info.get("regular_market_previous_close") or 0)
                if not price:
                    continue
                change = price - prev if prev else 0
                pct = (change / prev * 100) if prev else 0
                out[s] = {"price": price, "previous_close": prev, "change": change, "change_percent": pct}
            except Exception:
                continue
        return out
    except Exception:
        return {}


def _load_market_indices() -> Dict[str, Any]:
    now = time.time()
    # 1) 主源:腾讯财经(按腾讯代码查询,结果按标准代码 .INX/.IXIC 索引)
    tc_symbols = [i["tencent"] for i in _INDICES]
    quotes = _fetch_tencent_quotes(tc_symbols)
    used_source = "tencent"

    # 2) 备源:Yahoo Finance(按 yahoo 代码查,映射回标准代码)
    if len(quotes) < len(_INDICES):
        yahoo_map = {i["yahoo"]: i["symbol"] for i in _INDICES}
        yq = _fetch_yahoo_quotes(list(yahoo_map.keys()))
        for ysym, data in yq.items():
            std = yahoo_map.get(ysym)
            if std and std not in quotes:
                quotes[std] = data
        if yq:
            used_source = "yahoo_finance"

    # 3) 兜底:yfinance
    if len(quotes) < len(_INDICES):
        yahoo_map = {i["yahoo"]: i["symbol"] for i in _INDICES}
        yf_res = _fallback_yf(list(yahoo_map.keys()))
        for ysym, data in yf_res.items():
            std = yahoo_map.get(ysym)
            if std and std not in quotes:
                quotes[std] = data
        if yf_res:
            used_source = "yfinance"

    items: List[Dict[str, Any]] = []
    for meta in _INDICES:
        q = quotes.get(meta["symbol"]) or {}
        items.append({
            "symbol": meta["symbol"],
            "name": meta["name"],
            "region": meta["region"],
            "price": q.get("price"),
            "change": q.get("change"),
            "change_percent": q.get("change_percent"),
            "available": q.get("price") is not None,
        })

    payload = {
        "indices": items,
        "data_available": any(i["available"] for i in items),
        "retrieved_at": now,
        "source": used_source,
    }
    return payload


@router.get("/indices")
def get_market_indices():
    """返回主要指数实时报价(带 30s 内存缓存)。

    数据源优先级:腾讯财经 → Yahoo Finance → yfinance
    """
    payload = cache.get_or_set(_MARKET_CACHE_KEY, _CACHE_TTL, _load_market_indices)
    return {
        **payload,
        "indices": [dict(item) for item in payload.get("indices") or []],
    }
