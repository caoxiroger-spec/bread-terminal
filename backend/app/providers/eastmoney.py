"""东方财富 (East Money) Provider。

使用东方财富公开行情接口获取 A股/港股/美股的历史 K 线与实时行情,无需 API key。
适用于部署在可访问 eastmoney.com 的网络(如国内)时,作为 Yahoo 的替代真实数据源。

东方财富证券 ID(secid)为 市场.代码 形式:
  - 1 = 上交所, 0 = 深交所, 116 = 港股, 107 = 美股。
历史 K 线接口: push2his.eastmoney.com/api/qt/stock/kline/get
实时行情接口:   push2.eastmoney.com/api/qt/stock/get
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, List

import httpx

from app.providers.base import (
    MarketDataProvider,
    ProviderUnavailableError,
    SourceMeta,
)

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0 Safari/537.36",
    "Referer": "https://quote.eastmoney.com/",
}

_KLINE_URL = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
_QUOTE_URL = "https://push2.eastmoney.com/api/qt/stock/get"


def _secid(ticker: str) -> str:
    """把 ticker 解析成东方财富 secid(市场.代码)。"""
    t = ticker.strip().upper()
    if "." in t and t.split(".", 1)[0].isdigit():
        return t  # 已是 secid 形式, 如 1.600519
    if t.isalpha():
        return f"105.{t}"            # 美股
    if t.isdigit():
        if len(t) == 5:
            return f"116.{t}"        # 港股
        if len(t) == 6:
            return f"1.{t}" if t.startswith("6") else f"0.{t}"  # A股
    return f"107.{t}"                # 兜底按美股处理


def _range_to_begend(range: str):
    """返回 (beg, end) 日期字符串 YYYYMMDD。"""
    today = datetime.now()
    end = "20500101"
    span = {
        "1D": 5, "1W": 10, "1M": 30, "3M": 90, "6M": 180,
        "1Y": 365, "5Y": 365 * 5,
        "YTD": (today - datetime(today.year, 1, 1)).days,
        "MAX": 0,
    }.get(range, 365)
    if span == 0:
        return "0", end
    beg = (today - timedelta(days=span)).strftime("%Y%m%d")
    return beg, end


def _currency_of(secid: str) -> str:
    return "CNY" if secid.startswith(("1.", "0.", "116.")) else "USD"


class EastMoneyMarketProvider(MarketDataProvider):
    name = "eastmoney"

    def _get(self, url: str, timeout: float = 10.0) -> Dict[str, Any]:
        try:
            r = httpx.get(url, headers=_HEADERS, timeout=timeout)
            r.raise_for_status()
            return r.json()
        except Exception as e:
            raise ProviderUnavailableError(f"EastMoney request failed: {e}")

    def get_price_history(self, ticker: str, range: str = "1y") -> List[Dict[str, Any]]:
        """历史收盘价序列(用于 PriceChart),基于东方财富日 K 线。

        返回 [{"date": "YYYY-MM-DD", "close": float}, ...]。
        """
        secid = _secid(ticker)
        beg, end = _range_to_begend(range)
        url = (
            f"{_KLINE_URL}?secid={secid}"
            "&fields1=f1,f2,f3,f4,f5,f6"
            "&fields2=f51,f52,f53,f54,f55,f56,f57,f58"
            f"&klt=101&fqt=1&beg={beg}&end={end}"
        )
        data = self._get(url)
        klines = (data.get("data") or {}).get("klines") or []
        points: List[Dict[str, Any]] = []
        for line in klines:
            parts = line.split(",")
            if len(parts) < 3:
                continue
            try:
                close = float(parts[2])  # f53 = 收盘
            except (TypeError, ValueError):
                continue
            points.append({"date": parts[0], "close": close})
        return points

    def get_price(self, ticker: str) -> Dict[str, Any]:
        secid = _secid(ticker)
        data = self._get(f"{_QUOTE_URL}?secid={secid}&fields=f43,f57,f58")
        d = data.get("data") or {}
        try:
            price = float(d.get("f43"))
        except (TypeError, ValueError):
            raise ProviderUnavailableError("EastMoney price missing")
        return {
            "price": price,
            "currency": _currency_of(secid),
            "source": SourceMeta(provider="eastmoney", source_type="price").__dict__,
        }

    def get_market_snapshot(self, ticker: str) -> Dict[str, Any]:
        secid = _secid(ticker)
        fields = "f43,f57,f58,f116,f117,f162,f163,f167,f170"
        data = self._get(f"{_QUOTE_URL}?secid={secid}&fields={fields}")
        d = data.get("data") or {}
        currency = _currency_of(secid)

        def _f(k: str):
            v = d.get(k)
            try:
                return float(v)
            except (TypeError, ValueError):
                return None

        return {
            "price": _f("f43"),
            "change": _f("f167"),
            "change_percent": _f("f170"),
            "market_cap": _f("f116"),
            "currency": currency,
            "pe_ratio": _f("f162"),
            "pb_ratio": _f("f163"),
            "source": SourceMeta(
                provider="eastmoney", source_type="market", currency=currency
            ).__dict__,
        }
