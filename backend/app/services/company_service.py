"""公司数据加载编排服务。

组合 CompanyProfileProvider / MarketDataProvider / FinancialProvider / EstimateProvider,
统一处理缓存、来源记录、错误降级。
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.config import settings
from app.providers.base import ProviderError
from app.providers.registry import (
    get_company_profile_provider,
    get_estimate_provider,
    get_financial_provider,
    get_market_data_provider,
)
from app.services import cache


def normalize_ticker(ticker: str) -> str:
    return get_company_profile_provider().normalize_ticker(ticker)


def search(query: str) -> List[Dict[str, Any]]:
    """搜索公司。主 provider 失败/无结果时降级到 mock 静态池,避免上游限流导致搜索完全不可用。"""
    from app.providers.mock import MockProfileProvider

    primary = get_company_profile_provider()
    providers: List[Any] = [primary]
    if primary.name != "mock":
        providers.append(MockProfileProvider())

    _last_error: Optional[str] = None
    for provider in providers:
        try:
            results = provider.search(query)
            if isinstance(results, list) and results:
                return results
        except ProviderError as e:
            _last_error = e.message
            continue
    # 保持返回类型一致性,由调用方处理
    return []


def get_profile(ticker: str) -> Dict[str, Any]:
    cache_key = f"profile:{ticker.upper()}"

    def _fetch() -> Dict[str, Any]:
        try:
            profile = get_company_profile_provider().get_profile(ticker)
        except ProviderError as e:
            # 主数据源不可用 -> 腾讯实时行情(至少拿到公司名/交易所) -> 最后兜底
            try:
                from app.providers.tencent import TencentProfileProvider

                profile = TencentProfileProvider().get_profile(ticker)
            except Exception:
                profile = {"ticker": ticker.upper(), "name": ticker.upper(), "error": e.message,
                           "data_available": False}
        profile["last_updated"] = datetime.now(timezone.utc).isoformat()
        return profile

    return cache.get_or_set(cache_key, settings.cache_ttl_profile, _fetch)


def _market_providers():
    """返回按优先级排序的行情 provider 列表: 腾讯实时(默认主源) -> Yahoo -> mock。

    腾讯实时行情为国内直连、延迟最低的实时报价;Yahoo 作为二次降级(覆盖更多市场)。
    仅在 MARKET_DATA_PROVIDER=mock 或 APP_ENV=test 时追加 Mock,避免生产静默假价。
    """
    primary = get_market_data_provider()
    seen = {primary.name}
    yield primary
    if "tencent" not in seen:
        from app.providers.tencent import TencentMarketProvider

        seen.add("tencent")
        yield TencentMarketProvider()
    if "yahoo" not in seen:
        from app.providers.yahoo import YahooMarketProvider

        seen.add("yahoo")
        yield YahooMarketProvider()
    allow_mock = (
        settings.market_data_provider == "mock" or settings.app_env == "test"
    )
    if "mock" not in seen and allow_mock:
        from app.providers.mock import MockMarketProvider

        yield MockMarketProvider()


def get_market(ticker: str, force_refresh: bool = False) -> Dict[str, Any]:
    cache_key = f"market:{ticker.upper()}"

    def _fetch() -> Dict[str, Any]:
        _last_error: Optional[str] = None
        snap: Optional[Dict[str, Any]] = None
        for provider in _market_providers():
            try:
                snap = provider.get_market_snapshot(ticker)
                snap["data_available"] = True
                snap["is_demo"] = provider.name == "mock"
                snap["fallback"] = provider.name if provider.name != get_market_data_provider().name else None
                if snap["is_demo"]:
                    snap["warning"] = "Demo market data; configure a live provider for production use."
                break
            except Exception as e:
                last_error = str(e)
                continue
        if snap is None:
            snap = {"data_available": False, "error": last_error, "ticker": ticker}
        snap["last_updated"] = datetime.now(timezone.utc).isoformat()
        return snap

    if force_refresh:
        snap = _fetch()
        cache.set(cache_key, snap, settings.cache_ttl_price)
        return snap
    return cache.get_or_set(cache_key, settings.cache_ttl_price, _fetch)


def get_financials(ticker: str, force_refresh: bool = False) -> Dict[str, Any]:
    from copy import deepcopy
    from math import isfinite

    from app.services.excel_financials_service import has_financial_values, load_financials

    # Check the workbook's mtime before the provider TTL cache on every request.
    workbook = load_financials(ticker, force_refresh=force_refresh)
    if workbook and workbook.get("data_available"):
        return workbook
    cache_key = f"financials:v2:{ticker.upper()}"

    def _fetch() -> Dict[str, Any]:
        try:
            provider = get_financial_provider()
            fin = deepcopy(provider.get_financials(ticker))
            if fin.get("data_available") is False or not has_financial_values(fin):
                raise ValueError(f"{provider.name} returned no usable financial statements")
            source = fin.get("source") or {}
            is_demo = bool(provider.name == "mock" or fin.get("is_mock") or source.get("provider") == "mock")
            # An empty live response must not silently turn into demo financials.
            fin["data_available"], fin["is_demo"] = True, is_demo
            for rows in fin["data"].values():
                for row in rows:
                    for key, value in row.items():
                        if isinstance(value, float) and not isfinite(value):
                            row[key] = None
                    if is_demo:
                        row["is_actual"] = False
            if is_demo:
                source["is_actual"] = False
                source["warning"] = "Demo financial data; do not use as an investment fact."
            fin["source"] = source
            fin.setdefault("unit", source.get("unit"))
            fin.setdefault("currency", source.get("currency"))
        except Exception as exc:
            fin = {"data_available": False, "data": {}, "error": str(exc) or "Financial data unavailable"}
            if workbook:
                fin["error"] += f"; {workbook.get('error', 'Workbook financials unavailable')}"
        fin["last_updated"] = datetime.now(timezone.utc).isoformat()
        return fin

    cached = None if force_refresh else cache.get(cache_key)
    if cached is not None:
        return cached
    fin = _fetch()
    cache.set(cache_key, fin, settings.cache_ttl_financials if fin.get("data_available") else 60)
    return fin


def get_estimates(ticker: str) -> Dict[str, Any]:
    cache_key = f"estimates:{ticker.upper()}"

    def _fetch() -> Dict[str, Any]:
        try:
            est = get_estimate_provider().get_estimates(ticker)
            est["data_available"] = bool(est.get("available")) and not est.get("is_mock")
        except ProviderError as e:
            est = {"data_available": False, "error": e.message}
        est["last_updated"] = datetime.now(timezone.utc).isoformat()
        return est

    cached = cache.get(cache_key)
    if cached is not None:
        return cached
    data = _fetch()
    cache.set(cache_key, data, settings.cache_ttl_estimates if data.get("data_available") else 60)
    return data


# 当外部 provider 不可用时兜底,确保关注列表中的常见 ticker 至少能显示最近财报
_KNOWN_EARNINGS: Dict[str, Dict[str, Any]] = {
    "NVDA": {
        "last": {
            "date": "2026-08-26",
            "eps_estimate": 2.10,
            "reported_eps": 2.22,
            "surprise_pct": 5.71,
        },
        "result": "Beat",
        "source": {"provider": "demo_fixture", "source_type": "earnings"},
        "is_demo": True,
        "warning": "Demo earnings fixture; configure a live earnings provider for production use.",
    },
}


def _fallback_earnings(ticker: str) -> Optional[Dict[str, Any]]:
    return _KNOWN_EARNINGS.get(ticker.upper())


def get_earnings(ticker: str, force_refresh: bool = False) -> Dict[str, Any]:
    """获取最近/下次财报日期。优先 Yahoo earnings_dates,失败时使用兜底表。

    财报日期变化很慢,缓存时长与 estimates 一致(1 天)。
    """
    cache_key = f"earnings:{ticker.upper()}"

    def _fetch() -> Dict[str, Any]:
        _last_error: Optional[str] = None
        out: Optional[Dict[str, Any]] = None
        try:
            from app.providers.yahoo import YahooMarketProvider

            out = YahooMarketProvider().get_earnings(ticker)
        except Exception as e:
            last_error = str(e)

        if out is None:
            out = _fallback_earnings(ticker)

        if out is None:
            out = {"data_available": False, "error": last_error, "ticker": ticker}
        else:
            out["data_available"] = True
            if out.get("is_demo"):
                out.setdefault("warning", "Demo earnings data; configure a live provider for production use.")
        out["last_updated"] = datetime.now(timezone.utc).isoformat()
        return out

    if force_refresh:
        out = _fetch()
        cache.set(cache_key, out, settings.cache_ttl_estimates)
        return out
    return cache.get_or_set(cache_key, settings.cache_ttl_estimates, _fetch)
