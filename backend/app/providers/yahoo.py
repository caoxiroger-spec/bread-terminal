"""Yahoo Finance Provider。

使用 yfinance 库(包装 Yahoo 公开接口)获取行情与财报。
由于 Yahoo 为公开数据且通常无需 key,默认启用;若网络不可用则由上层
捕获 ProviderUnavailableError 并降级为缓存/「数据不可用」。
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List
import math

from app.providers.base import (
    CompanyProfileProvider,
    EstimateProvider,
    FinancialStatementProvider,
    MarketDataProvider,
    ProviderUnavailableError,
    SourceMeta,
)

try:  # 可选依赖,未安装时降级
    import yfinance as yf
except Exception:  # pragma: no cover
    yf = None


def market_time_from_yahoo(info: Dict[str, Any]) -> str | None:
    """Convert Yahoo regularMarketTime to a UTC ISO-8601 timestamp."""
    raw = None if info is None else info.get("regularMarketTime")
    if raw is None:
        return None
    if isinstance(raw, datetime):
        if raw.tzinfo is None:
            raw = raw.replace(tzinfo=timezone.utc)
        return raw.astimezone(timezone.utc).isoformat()
    try:
        timestamp = float(raw)
    except (TypeError, ValueError):
        return None
    return datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat()


class YahooMarketProvider(MarketDataProvider):
    name = "yahoo"

    def _ticker(self, ticker: str):
        if yf is None:
            raise ProviderUnavailableError("yfinance not installed; Yahoo provider unavailable")
        return yf.Ticker(ticker)

    def get_price(self, ticker: str) -> Dict[str, Any]:
        try:
            info = self._ticker(ticker).fast_info
            return {
                "price": float(info.get("last_price")),
                "currency": str(info.get("currency", "USD")),
                "source": SourceMeta(provider="yahoo", source_type="price").__dict__,
            }
        except Exception as e:
            raise ProviderUnavailableError(f"Yahoo price unavailable: {e}")

    def get_market_snapshot(self, ticker: str) -> Dict[str, Any]:
        try:
            info = self._ticker(ticker).info
            return {
                "price": info.get("currentPrice") or info.get("regularMarketPrice"),
                "change_percent": info.get("regularMarketChangePercent"),
                "market_cap": info.get("marketCap"),
                "ev": info.get("enterpriseValue"),
                "pe_ratio": info.get("trailingPE"),
                "forward_pe": info.get("forwardPE"),
                "ev_ebitda": info.get("enterpriseToEbitda"),
                "ps_ratio": info.get("priceToSalesTrailing12Months"),
                "ev_sales": info.get("enterpriseToRevenue"),
                "fcf_yield": info.get("freeCashFlowYield") if "freeCashFlowYield" in info else None,
                "dividend_yield": info.get("dividendYield"),
                "beta": info.get("beta"),
                "shares_outstanding": info.get("sharesOutstanding"),
                "fifty_two_week_high": info.get("fiftyTwoWeekHigh"),
                "fifty_two_week_low": info.get("fiftyTwoWeekLow"),
                "currency": info.get("currency", "USD"),
                "market_time": market_time_from_yahoo(info),
                "source": SourceMeta(
                    provider="yahoo",
                    source_type="market",
                    currency=info.get("currency", "USD"),
                ).__dict__,
            }
        except Exception as e:
            raise ProviderUnavailableError(f"Yahoo market snapshot unavailable: {e}")

    def get_earnings(self, ticker: str) -> Dict[str, Any]:
        """返回最近/下次财报日期、EPS 实际/预期及 Beat/Miss 判断。"""
        if yf is None:
            raise ProviderUnavailableError("yfinance not installed")
        try:
            t = self._ticker(ticker)
            df = t.earnings_dates
            if df is None or getattr(df, "empty", True):
                raise ProviderUnavailableError("No earnings dates returned")

            def _f(v):
                if v is None:
                    return None
                try:
                    if v != v:  # NaN
                        return None
                    return float(v)
                except Exception:
                    return None

            from datetime import datetime, timezone
            now = datetime.now(timezone.utc)
            last = None
            next_one = None
            # earnings_dates 索引为日期(UTC),列包含 EPS Estimate / Reported EPS / Surprise(%)
            for idx, row in df.iterrows():
                dt = idx
                if hasattr(dt, "tz_localize"):
                    if dt.tz is None:
                        dt = dt.tz_localize("UTC")
                # 已发布财报取最近一个过去日期
                if dt.date() <= now.date():
                    last = {
                        "date": dt.date().isoformat(),
                        "eps_estimate": _f(row.get("EPS Estimate")),
                        "reported_eps": _f(row.get("Reported EPS")),
                        "surprise_pct": _f(row.get("Surprise(%)")),
                    }
                elif next_one is None:
                    next_one = {"date": dt.date().isoformat(), "eps_estimate": _f(row.get("EPS Estimate"))}

            if last is None:
                raise ProviderUnavailableError("No past earnings dates")

            # 尝试补充最近季度实际收入(来自利润表),仅作为辅助信息
            try:
                inc = t.quarterly_income_stmt
                if inc is not None and not getattr(inc, "empty", True):
                    revenue_row = inc.loc["Total Revenue"] if "Total Revenue" in inc.index else None
                    if revenue_row is None and "Revenue" in inc.index:
                        revenue_row = inc.loc["Revenue"]
                    if revenue_row is not None and len(revenue_row) > 0:
                        latest_col = revenue_row.index[-1]
                        latest_rev = _f(revenue_row.iloc[-1])
                        if latest_rev:
                            last["revenue_actual"] = latest_rev
            except Exception:
                pass

            result = None
            if last.get("reported_eps") is not None and last.get("eps_estimate") is not None:
                if last["reported_eps"] > last["eps_estimate"]:
                    result = "Beat"
                elif last["reported_eps"] < last["eps_estimate"]:
                    result = "Miss"
                else:
                    result = "Meet"
            return {
                "last": last,
                "next": next_one,
                "result": result,
                "source": SourceMeta(provider="yahoo", source_type="earnings", currency="USD").__dict__,
            }
        except Exception as e:
            raise ProviderUnavailableError(f"Yahoo earnings unavailable: {e}")

    def get_price_history(self, ticker: str, range: str = "1y") -> List[Dict[str, Any]]:
        """历史收盘价序列(用于 PriceChart 走势图),基于 yfinance .history()。

        返回 [{"date": "YYYY-MM-DD", "close": float}, ...];空列表表示无数据。
        """
        period_map = {
            "1D": "1d", "1W": "5d", "1M": "1mo", "3M": "3mo",
            "6M": "6mo", "1Y": "1y", "5Y": "5y", "YTD": "ytd", "MAX": "max",
        }
        period = period_map.get(range, "1y")
        try:
            df = self._ticker(ticker).history(period=period, auto_adjust=False)
        except Exception as e:
            raise ProviderUnavailableError(f"Yahoo price history unavailable: {e}")
        if df is None or getattr(df, "empty", True):
            return []
        points: List[Dict[str, Any]] = []
        for dt, row in df.iterrows():
            try:
                close = float(row["Close"])
            except (TypeError, ValueError, KeyError):
                continue
            date_str = dt.strftime("%Y-%m-%d") if hasattr(dt, "strftime") else str(dt)[:10]
            points.append({"date": date_str, "close": close})
        return points


class YahooProfileProvider(CompanyProfileProvider):
    name = "yahoo"

    def get_profile(self, ticker: str) -> Dict[str, Any]:
        try:
            info = yf.Ticker(ticker).info
            return {
                "ticker": ticker.upper(),
                "name": info.get("longName") or info.get("shortName") or ticker,
                "exchange": info.get("exchange"),
                "currency": info.get("currency", "USD"),
                "sector": info.get("sector"),
                "industry": info.get("industry"),
                "country": info.get("country"),
                "website": info.get("website"),
                "description": info.get("longBusinessSummary"),
                "is_mock": False,
            }
        except Exception as e:
            raise ProviderUnavailableError(f"Yahoo profile unavailable: {e}")

    def search(self, query: str) -> List[Dict[str, Any]]:
        try:
            results = yf.Search(query, max_results=8)
            out = []
            for r in results.quotes or []:
                out.append({
                    "ticker": r.get("symbol"),
                    "name": r.get("longname") or r.get("shortname"),
                    "exchange": r.get("exchDisp"),
                    "currency": None,
                    "sector": None,
                })
            return out
        except Exception as e:
            raise ProviderUnavailableError(f"Yahoo search unavailable: {e}")

    def normalize_ticker(self, ticker: str) -> str:
        return ticker.upper()


class YahooFinancialProvider(FinancialStatementProvider):
    name = "yahoo"

    def get_financials(self, ticker: str, years: int = 10) -> Dict[str, Any]:
        try:
            t = yf.Ticker(ticker)
            income = t.income_stmt
            balance = t.balance_sheet
            cashflow = t.cashflow
            return {
                "data": {
                    "income": _stmt_to_list(income),
                    "balance": _stmt_to_list(balance),
                    "cashflow": _stmt_to_list(cashflow),
                },
                "source": SourceMeta(provider="yahoo", source_type="financial", currency="USD", unit="raw").__dict__,
            }
        except Exception as e:
            raise ProviderUnavailableError(f"Yahoo financials unavailable: {e}")


class YahooEstimateProvider(EstimateProvider):
    name = "yahoo"

    def get_estimates(self, ticker: str) -> Dict[str, Any]:
        try:
            t = yf.Ticker(ticker)
            targets = {}
            for key, value in (t.analyst_price_targets or {}).items():
                try:
                    number = float(value)
                    if math.isfinite(number):
                        targets[str(key)] = number
                except (TypeError, ValueError):
                    pass
            def periods(frame):
                if frame is None or frame.empty:
                    return []
                rows = []
                for period, values in frame.iterrows():
                    row = {"period": str(period)}
                    for key, value in values.items():
                        try:
                            number = float(value)
                            row[str(key)] = number if math.isfinite(number) else None
                        except (ValueError, TypeError):
                            row[str(key)] = str(value)
                    rows.append(row)
                return rows
            revenue = periods(t.revenue_estimate)
            earnings = periods(t.earnings_estimate)
            return {"is_mock": False, "available": bool(targets or revenue or earnings), "targets": targets,
                    "revenue": revenue, "earnings": earnings, "source": "Yahoo Finance analyst estimates",
                    "source_url": f"https://finance.yahoo.com/quote/{ticker}/analysis/",
                    "assumption_disclosure": "聚合目标价及收入/EPS预期；不包含各机构未公开的 WACC、终值或完整 DCF 假设。"}
        except Exception as e:
            raise ProviderUnavailableError(f"Yahoo estimates unavailable: {e}")


def _stmt_to_list(df):
    """把 yfinance DataFrame 转为按年份的 dict 列表。"""
    if df is None or df.empty:
        return []
    out = []
    for col in df.columns:
        row = {"period": str(col), "fiscal_year": _fy(col)}
        for idx, val in df[col].items():
            try:
                row[str(idx)] = float(val)
            except (TypeError, ValueError):
                row[str(idx)] = None
        out.append(row)
    return out


def _fy(period) -> int:
    try:
        return int(str(period)[:4])
    except (TypeError, ValueError):
        return 0
