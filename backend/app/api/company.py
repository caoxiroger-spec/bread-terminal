"""公司相关 API。"""
from __future__ import annotations

import time
import math
from datetime import date, datetime, timedelta, timezone
from typing import List

from fastapi import APIRouter, HTTPException, Query

from app.config import settings
from app.schemas.company import CompanyOut, FinancialDataOut, MarketDataOut, SearchResult
from app.services import cache, company_service
from app.services.fx import infer_quote_currency

router = APIRouter(prefix="/company", tags=["company"])


@router.get("/search", response_model=List[SearchResult])
def search(q: str = Query(..., min_length=1)):
    try:
        results = company_service.search(q)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    # 处理 service 可能返回的 error dict
    if isinstance(results, dict) and "error" in results:
        raise HTTPException(status_code=502, detail=results["error"])
    return results


@router.get("/{ticker}", response_model=CompanyOut)
def get_company(ticker: str):
    return company_service.get_profile(ticker)


@router.get("/{ticker}/market", response_model=MarketDataOut)
def get_market(ticker: str, refresh: bool = Query(False)):
    return company_service.get_market(ticker, force_refresh=refresh)


@router.get("/{ticker}/financials", response_model=List[FinancialDataOut])
def get_financials(ticker: str, refresh: bool = Query(False)):
    fin = company_service.get_financials(ticker, force_refresh=refresh)
    if not fin.get("data_available"):
        raise HTTPException(status_code=404, detail=fin.get("error", "Financial data unavailable"))
    data = fin.get("data", {})
    out = []
    for stmt_type, rows in data.items():
        for row in rows:
            item = FinancialDataOut(
                period=row.get("period"),
                fiscal_year=row.get("fiscal_year", 0),
                statement_type=stmt_type,
                currency=fin.get("currency") or row.get("currency"),
                unit=fin.get("unit"),
                is_actual=row.get("is_actual", True),
                data=row,
                source=fin.get("source"),
            )
            out.append(item)
    return out


@router.get("/{ticker}/estimates")
def get_estimates(ticker: str):
    return company_service.get_estimates(ticker)


@router.get("/{ticker}/earnings")
def get_earnings(ticker: str, refresh: bool = Query(False)):
    """最近/下次财报日期、EPS 实际/预期及 Beat/Miss 判断。"""
    return company_service.get_earnings(ticker, force_refresh=refresh)


@router.get("/{ticker}/snapshot")
def get_snapshot(ticker: str, refresh: bool = Query(False)):
    """Dashboard 顶部快照:公司信息 + 市场数据。"""
    profile = company_service.get_profile(ticker)
    market = company_service.get_market(ticker, force_refresh=refresh)
    return {"company": profile, "market": market}


_HISTORY_DAYS = {"1D": 7, "1W": 7, "1M": 31, "3M": 93, "6M": 186, "1Y": 366, "5Y": 1830}


def _clean_price_points(points, period, today=None):
    today = today or date.today()
    start = today.replace(month=1, day=1) if period == "YTD" else (
        date.min if period == "MAX" else today - timedelta(days=_HISTORY_DAYS[period]))
    unique = {}
    for point in points if isinstance(points, list) else []:
        try:
            stamp = date.fromisoformat(point["date"])
            value = point["close"]
            close = float(value)
            if not isinstance(value, bool) and math.isfinite(close) and close > 0 and start <= stamp <= today:
                unique[stamp.isoformat()] = close
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    cleaned = [{"date": stamp, "close": close} for stamp, close in sorted(unique.items())]
    return cleaned[-1:] if period == "1D" else cleaned


@router.get("/{ticker}/price-history")
def get_price_history(ticker: str, range: str = Query("1y")):
    """价格历史(收盘价序列),用于 PriceChart 走势图。

    优先行情 provider 历史能力(腾讯 K 线),回退 yfinance。
    结果走统一缓存层(内存+磁盘),降低对上游的重复请求、规避频率限制;
    失败结果仅缓存 60 秒,便于上游恢复后快速重试。
    """
    range = range.upper()
    if range not in {*_HISTORY_DAYS, "YTD", "MAX"}:
        raise HTTPException(status_code=422, detail="Unsupported price history range")
    # Previous desktop caches could contain unbounded or malformed series.
    key = f"price_history:v2:{ticker.upper()}:{range}"
    hit = cache.get(key)
    if isinstance(hit, dict):
        cleaned = _clean_price_points(hit.get("points"), range)
        if cleaned == hit.get("points") and bool(cleaned) == bool(hit.get("data_available")):
            return hit
        cache.delete(key)

    def _store(resp, ttl: int = settings.cache_ttl_price_history):
        cache.set(key, resp, ttl)
        return resp

    def _currency(provider_currency=None):
        return infer_quote_currency(ticker, provider_currency)

    # 1) 优先使用当前配置的行情 provider 的历史能力(如腾讯 K 线)
    try:
        from app.providers.registry import get_price_history_provider

        prov = get_price_history_provider()
        if hasattr(prov, "get_price_history"):
            pts = _clean_price_points(prov.get_price_history(ticker, range), range)
            if pts:
                provider_ccy = getattr(prov, "currency", None)
                return _store({
                    "ticker": ticker,
                    "range": range,
                    "currency": _currency(provider_ccy),
                    "data_available": True,
                    "points": pts,
                    "message": None,
                    "source": prov.name,
                    "retrieved_at": datetime.now(timezone.utc).isoformat(),
                })
    except Exception:
        pass
    # 2) 回退 yfinance
    period_map = {
        "1D": "1d", "1W": "5d", "1M": "1mo", "3M": "3mo", "6M": "6mo",
        "1Y": "1y", "5Y": "5y", "YTD": "ytd", "MAX": "max",
    }
    period = period_map.get(range, "1y")
    try:
        import yfinance as yf
    except Exception:
        return _store({
            "ticker": ticker, "range": range, "currency": _currency(),
            "data_available": False, "points": [],
            "message": "价格历史数据源不可用(yfinance 未安装且无行情 provider 历史能力)",
        }, ttl=60)
    try:
        instrument = yf.Ticker(ticker)
        df = instrument.history(period=period)
        points = []
        for dt, row in df.iterrows():
            points.append({
                "date": dt.strftime("%Y-%m-%d") if hasattr(dt, "strftime") else str(dt),
                "close": float(row["Close"]),
            })
        points = _clean_price_points(points, range)
        yahoo_ccy = None
        try:
            yahoo_ccy = (getattr(instrument, "fast_info", {}) or {}).get("currency")
        except Exception:
            yahoo_ccy = None
        return _store({
            "ticker": ticker, "range": range, "currency": _currency(yahoo_ccy),
            "data_available": len(points) > 0, "points": points,
            "message": None if points else "该区间无价格数据",
            "source": "yfinance",
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
        })
    except Exception as e:
        return _store({
            "ticker": ticker, "range": range, "currency": _currency(),
            "data_available": False, "points": [],
            "message": f"价格历史获取失败:{e}",
        }, ttl=60)
