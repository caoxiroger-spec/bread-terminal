"""腾讯行情 Provider。

使用腾讯财经公开行情接口(无需 API Key, 国内直连快)获取美股实时行情:
    GET https://qt.gtimg.cn/q=usAAPL
返回形如 v_usAAPL="...~...~..." 的字符串, 用 ~ 分割字段。

同时实现 CompanyProfileProvider, 从行情返回中提取公司名称/交易所等基本信息,
供 Yahoo 不可用时降级使用。

重要: 数据来自公开行情接口, 仅供研究参考。
"""
from __future__ import annotations

import re
from math import isfinite
from datetime import datetime
from zoneinfo import ZoneInfo
from typing import Any, Dict, List, Optional

import httpx

from app.providers.base import (
    CompanyProfileProvider,
    MarketDataProvider,
    ProviderError,
    SourceMeta,
)

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36",
    "Referer": "https://gu.qq.com/",
}


def _fetch_quote(ticker: str, timeout: float = 6.0) -> List[str]:
    """拉取腾讯行情并拆分为字段列表。失败时抛 ProviderError。"""
    symbol = ticker.strip().upper().replace("-", ".").replace("_", ".")
    url = f"https://qt.gtimg.cn/q=us{symbol}"
    try:
        r = httpx.get(url, headers=_HEADERS, timeout=timeout)
        r.raise_for_status()
    except Exception as e:
        raise ProviderError(f"Tencent quote request failed for {ticker}: {e}")
    m = re.search(r'"(.*)"', r.text)
    if not m:
        raise ProviderError(f"Tencent quote response malformed for {ticker}")
    parts = m.group(1).split("~")
    if len(parts) < 36 or _f(parts[3]) is None or _f(parts[3]) <= 0:
        raise ProviderError(f"Tencent quote empty for {ticker}")
    return parts


def _f(v: Optional[str]) -> Optional[float]:
    """安全转 float。"""
    if v is None:
        return None
    v = str(v).strip()
    if v == "" or v == "-":
        return None
    try:
        value = float(v)
        return value if isfinite(value) else None
    except (TypeError, ValueError):
        return None


def _exchange_from_code(code: str) -> Optional[str]:
    code = (code or "").upper()
    if code.endswith(".OQ") or "NAS" in code:
        return "NASDAQ"
    if code.endswith(".N") or "NYQ" in code:
        return "NYSE"
    return None


class TencentMarketProvider(MarketDataProvider):
    name = "tencent"

    def get_price(self, ticker: str) -> Dict[str, Any]:
        parts = _fetch_quote(ticker)
        return {
            "price": _f(parts[3]),
            "currency": parts[35] or "USD",
            "source": SourceMeta(provider="tencent", source_type="price").__dict__,
        }

    def get_usdcny(self) -> Optional[float]:
        """Return the public spot USD/CNY quote used for RMB model comparison."""
        try:
            response = httpx.get("https://qt.gtimg.cn/q=fxUSDCNY", headers=_HEADERS, timeout=4.0)
            response.raise_for_status()
            match = re.search(r'v_fxUSDCNY="([^"]*)"', response.text)
            if not match:
                return None
            parts = match.group(1).split("~")
            value = _f(parts[3]) if len(parts) > 3 and parts[2] == "USDCNY" else None
            return value if value is not None and value > 0 else None
        except Exception:
            return None

    def get_market_snapshot(self, ticker: str) -> Dict[str, Any]:
        parts = _fetch_quote(ticker)
        currency = parts[35] or "USD"
        market_cap_yi = _f(parts[45]) if len(parts) > 45 else None
        shares = _f(parts[62]) if len(parts) > 62 else None
        market_time = parts[30] if len(parts) > 30 else None
        if market_time:
            try:
                market_time = datetime.fromisoformat(market_time.replace(" ", "T"))
                if market_time.tzinfo is None:
                    market_time = market_time.replace(tzinfo=ZoneInfo("America/New_York"))
            except (ValueError, TypeError):
                market_time = None
        return {
            "ticker": ticker.upper(),
            "price": _f(parts[3]),
            "change": _f(parts[31]),
            "change_percent": _f(parts[32]),
            "currency": currency,
            "market_cap": market_cap_yi * 1e8 if market_cap_yi else None,
            "ev": None,
            "pe_ratio": _f(parts[39]) if len(parts) > 39 else None,
            "forward_pe": None,
            "ev_ebitda": None,
            "ps_ratio": None,
            "ev_sales": None,
            "fcf_yield": None,
            "dividend_yield": None,
            "beta": None,
            "shares_outstanding": shares,
            # 腾讯行情字段 48/49 为 52 周最高/最低价
            "fifty_two_week_high": _f(parts[48]) if len(parts) > 48 else None,
            "fifty_two_week_low": _f(parts[49]) if len(parts) > 49 else None,
            "market_time": market_time,
            "source": SourceMeta(
                provider="tencent",
                source_type="market",
                currency=currency,
                url="https://gu.qq.com/us" + ticker.upper(),
            ).__dict__,
            "is_mock": False,
        }

    def _kline_code(self, ticker: str) -> str:
        """把 ticker 映射为腾讯 K 线接口代码。

        腾讯 K 线接口要求带市场后缀: 美股必须用 usNVDA.OQ / usAAPL.OQ 这种
        「us + 市场代码」形式, 否则只返回首尾两根 K 线。这里从实时行情接口
        获取真实市场代码(如 NVDA.OQ)来构造。
        """
        t = ticker.strip().upper()
        if t.startswith("US"):
            base = t[2:]
            return f"us{base}"
        if "." in t:
            code, _, ex = t.partition(".")
            if ex in ("OQ", "N", "NY", "PC"):
                return f"us{t}"  # 已是 usNVDA.OQ 形式
            if ex == "HK":
                return f"hk{code.zfill(5)}"
            if ex in ("SH", "SZ"):
                prefix = {"SH": "sh", "SZ": "sz"}[ex]
                return f"{prefix}{code}"
        if t.isalpha():
            # 美股裸代码: 先从实时行情拿市场代码(如 NVDA.OQ)
            try:
                parts = _fetch_quote(t)
                if len(parts) > 2 and "." in parts[2]:
                    return f"us{parts[2].upper()}"
            except Exception:
                pass
            return f"us{t}"
        if t.isdigit():
            if len(t) == 5:
                return f"hk{t}"
            if len(t) == 6:
                return f"sh{t}" if t.startswith("6") else f"sz{t}"
        return f"us{t}"

    def get_price_history(self, ticker: str, range: str = "1y") -> List[Dict[str, Any]]:
        """腾讯日/月 K 线历史收盘价。range: 1M/3M/1Y/5Y/YTD/MAX。

        使用 newfqkline 接口(前复权日 K),旧 app/kline/kline 接口已失效。
        美股需带交易所后缀(usNVDA.OQ)才能取到完整序列。
        """
        from datetime import datetime as _dt

        code = self._kline_code(ticker)
        ktype, count = {
            "1M": ("day", 22),
            "3M": ("day", 66),
            "1Y": ("day", 250),
            "5Y": ("day", 1500),
            "MAX": ("day", 2000),
        }.get(range, ("day", 250))
        if range == "YTD":
            start = _dt.now().replace(month=1, day=1).strftime("%Y-%m-%d")
            url = f"https://web.ifzq.gtimg.cn/appstock/app/newfqkline/get?param={code},day,{start},{_dt.now().strftime('%Y-%m-%d')},320,qfq"
        else:
            url = f"https://web.ifzq.gtimg.cn/appstock/app/newfqkline/get?param={code},{ktype},,,{count},qfq"
        try:
            r = httpx.get(url, headers=_HEADERS, timeout=10.0)
            r.raise_for_status()
        except Exception as e:
            raise ProviderError(f"Tencent kline request failed for {ticker}: {e}")
        try:
            node = r.json().get("data", {}).get(code)
        except Exception:
            node = None
        if not node:
            return []
        rows = node.get("qfqday") or node.get("day") or []
        out: List[Dict[str, Any]] = []
        for row in rows:
            if isinstance(row, list) and len(row) > 2:
                close = _f(row[2])
                if close is not None:
                    out.append({"date": str(row[0]), "close": close})
        return out


class TencentProfileProvider(CompanyProfileProvider):
    name = "tencent"

    def get_profile(self, ticker: str) -> Dict[str, Any]:
        parts = _fetch_quote(ticker)
        name_en = parts[46] if len(parts) > 46 and parts[46] else (parts[1] or ticker.upper())
        currency = parts[35] or "USD"
        return {
            "ticker": ticker.upper(),
            "name": str(name_en).strip(),
            "exchange": _exchange_from_code(parts[2] if len(parts) > 2 else ""),
            "currency": currency,
            "sector": None,
            "industry": None,
            "country": None,
            "website": None,
            "description": None,
            "is_mock": False,
        }

    def search(self, query: str) -> List[Dict[str, Any]]:
        # 腾讯接口不支持搜索; 上层会降级到 mock/兜底
        return []

    def normalize_ticker(self, ticker: str) -> str:
        return ticker.upper()
