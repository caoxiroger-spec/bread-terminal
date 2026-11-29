"""DCF 默认假设生成:基于真实财务数据计算合理的默认 DCF 输入。

当用户首次访问某 ticker 时,前端请求此端点获取基于:
- 真实 trailing 12m 收入/EBIT/EBITDA
- 真实资产负债(cash/debt)
- 真实 beta & market cap → 自动算 WACC
- 历史增长率(2-3 年 CAGR) → 保守前瞻增长
- analyst consensus growth(若有)
- trailing P/E、forward P/E → 推算市场预期增长

输出 base/bear/bull 三情景所需全部输入,前端用此替换硬编码 DCF_DEFAULTS。
"""
from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from typing import Any, Dict, Optional

from app.providers.registry import get_market_data_provider

log = logging.getLogger(__name__)
_financial_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="financials")
_financial_lock = threading.Lock()
_financial_jobs = {}


# ============================================================
# Fallback 表:基于公开 2026 年财报估算,用于 yfinance 限速/不可用时
# (rev/ebit/da/capex/nwc 单位: $B, shares 单位: 股, currentPrice 单位: $)
# ============================================================
_FALLBACK_DEFAULTS: Dict[str, Dict[str, Any]] = {
    "NVDA": dict(rev=130.5, ebit=75.9, da=4.7, capex=6.3, nwc=2.4, shares=24.15e9,
                  cash=11.6, debt=8.5, beta=1.7, growth=0.22, margin=0.58, wacc=0.09, tgr=0.035,
                  current_price=219.0),
    "AMD":  dict(rev=25.8, ebit=6.8, da=1.5, capex=1.1, nwc=0.5, shares=1.63e9,
                 cash=5.4, debt=2.4, beta=1.6, growth=0.18, margin=0.27, wacc=0.10, tgr=0.030,
                 current_price=457.0),
    "AVGO": dict(rev=51.6, ebit=28.4, da=8.2, capex=2.4, nwc=0.8, shares=4.76e9,
                 cash=9.0, debt=70.0, beta=1.1, growth=0.12, margin=0.55, wacc=0.085, tgr=0.030,
                 current_price=369.0),
    "MU":   dict(rev=31.2, ebit=10.0, da=8.3, capex=12.0, nwc=1.2, shares=1.13e9,
                 cash=8.0, debt=13.0, beta=1.3, growth=0.18, margin=0.32, wacc=0.095, tgr=0.030,
                 current_price=941.0),
    "TSM":  dict(rev=105.0, ebit=53.5, da=18.0, capex=30.0, nwc=4.0, shares=5.19e9,
                 cash=20.0, debt=25.0, beta=0.9, growth=0.14, margin=0.50, wacc=0.085, tgr=0.030,
                 current_price=414.0),
    "AAPL": dict(rev=410.0, ebit=125.0, da=12.0, capex=12.0, nwc=5.0, shares=15.1e9,
                 cash=60.0, debt=100.0, beta=1.2, growth=0.05, margin=0.30, wacc=0.085, tgr=0.025,
                 current_price=326.0),
    "MSFT": dict(rev=270.0, ebit=130.0, da=15.0, capex=30.0, nwc=8.0, shares=7.43e9,
                 cash=80.0, debt=60.0, beta=0.9, growth=0.12, margin=0.48, wacc=0.085, tgr=0.030,
                 current_price=500.0),
    "GOOGL":dict(rev=350.0, ebit=125.0, da=18.0, capex=50.0, nwc=10.0, shares=12.2e9,
                 cash=110.0, debt=30.0, beta=1.0, growth=0.10, margin=0.36, wacc=0.085, tgr=0.030,
                 current_price=335.0),
    "AMZN": dict(rev=620.0, ebit=75.0, da=50.0, capex=80.0, nwc=15.0, shares=10.7e9,
                 cash=90.0, debt=80.0, beta=1.2, growth=0.10, margin=0.12, wacc=0.090, tgr=0.030,
                 current_price=255.0),
    "META": dict(rev=185.0, ebit=80.0, da=20.0, capex=40.0, nwc=5.0, shares=2.55e9,
                 cash=70.0, debt=20.0, beta=1.2, growth=0.12, margin=0.43, wacc=0.090, tgr=0.030,
                 current_price=580.0),
    "TSLA": dict(rev=100.0, ebit=8.0, da=12.0, capex=12.0, nwc=3.0, shares=3.18e9,
                 cash=30.0, debt=10.0, beta=2.0, growth=0.10, margin=0.08, wacc=0.115, tgr=0.025,
                 current_price=357.0),
    "NFLX": dict(rev=40.0, ebit=8.0, da=0.5, capex=0.5, nwc=0.5, shares=0.43e9,
                 cash=8.0, debt=15.0, beta=1.2, growth=0.10, margin=0.20, wacc=0.090, tgr=0.025,
                 current_price=81.0),
    "INTC": dict(rev=55.0, ebit=3.0, da=12.0, capex=22.0, nwc=3.0, shares=4.28e9,
                 cash=8.0, debt=50.0, beta=1.3, growth=0.03, margin=0.05, wacc=0.105, tgr=0.020,
                 current_price=89.0),
    "QCOM": dict(rev=39.0, ebit=11.0, da=2.5, capex=1.0, nwc=1.0, shares=1.11e9,
                 cash=10.0, debt=15.0, beta=1.3, growth=0.06, margin=0.28, wacc=0.090, tgr=0.030,
                 current_price=166.0),
    "TXN":  dict(rev=16.0, ebit=6.0, da=2.0, capex=5.0, nwc=1.0, shares=0.91e9,
                 cash=2.5, debt=13.0, beta=0.9, growth=0.03, margin=0.38, wacc=0.085, tgr=0.025,
                 current_price=252.0),
    "CRM":  dict(rev=37.0, ebit=9.0, da=2.5, capex=1.0, nwc=0.8, shares=0.96e9,
                 cash=8.0, debt=8.0, beta=1.3, growth=0.10, margin=0.24, wacc=0.095, tgr=0.030,
                 current_price=255.0),
    "ORCL": dict(rev=55.0, ebit=20.0, da=4.0, capex=8.0, nwc=2.0, shares=2.78e9,
                 cash=10.0, debt=80.0, beta=1.0, growth=0.10, margin=0.36, wacc=0.090, tgr=0.030,
                 current_price=141.0),
    "ADBE": dict(rev=21.0, ebit=8.0, da=0.7, capex=0.4, nwc=0.3, shares=0.46e9,
                 cash=8.0, debt=6.0, beta=1.3, growth=0.10, margin=0.38, wacc=0.090, tgr=0.030,
                 current_price=288.0),
    "SHOP": dict(rev=8.5, ebit=1.0, da=0.2, capex=0.1, nwc=0.2, shares=1.30e9,
                 cash=5.0, debt=1.0, beta=2.4, growth=0.18, margin=0.12, wacc=0.115, tgr=0.030,
                 current_price=141.0),
    "SAP":  dict(rev=37.0, ebit=10.0, da=1.5, capex=0.4, nwc=0.5, shares=1.23e9,
                 cash=10.0, debt=10.0, beta=1.0, growth=0.08, margin=0.27, wacc=0.085, tgr=0.030,
                 current_price=212.0),
}


def _fallback_for(ticker: str) -> Optional[Dict[str, Any]]:
    return _FALLBACK_DEFAULTS.get(ticker.upper())


def _safe_div(a: Optional[float], b: Optional[float]) -> Optional[float]:
    if a is None or b is None or b == 0:
        return None
    return a / b


def _yfinance_financials_raw(ticker: str) -> Dict[str, Any]:
    """从 yfinance 拉取真实财务数据(无超时控制,由外层包装)。"""
    # 抑制 yfinance 大量 cookie/crumb 调试/警告输出
    logging.getLogger("yfinance").setLevel(logging.CRITICAL)
    out: Dict[str, Any] = {}
    try:
        import yfinance as yf
        t = yf.Ticker(ticker)
        info = {}
        try:
            info = t.info or {}
        except Exception:
            info = {}

        revenue = None
        ebit = None
        da = None
        try:
            inc = t.income_stmt
            if inc is not None and not inc.empty:
                cols = list(inc.columns)
                if cols:
                    latest = inc[cols[0]]
                    revenue = _to_num(latest.get("Total Revenue"))
                    ebit = _to_num(latest.get("Operating Income"))
                    da = _to_num(latest.get("Depreciation And Amortization")) or _to_num(latest.get("Reconciled Depreciation"))
                    if len(cols) >= 2:
                        prev = inc[cols[1]]
                        prev_rev = _to_num(prev.get("Total Revenue"))
                        if revenue and prev_rev and prev_rev > 0:
                            out["historical_cagr"] = (revenue / prev_rev) - 1.0
        except Exception as e:
            log.debug("yfinance income failed for %s: %s", ticker, e)

        cash = None
        debt = None
        try:
            bs = t.balance_sheet
            if bs is not None and not bs.empty:
                cols = list(bs.columns)
                if cols:
                    latest = bs[cols[0]]
                    cash = _to_num(latest.get("Cash And Cash Equivalents")) or _to_num(latest.get("Cash Cash Equivalents And Short Term Investments"))
                    debt = _to_num(latest.get("Total Debt")) or _to_num(latest.get("Long Term Debt"))
        except Exception as e:
            log.debug("yfinance balance failed for %s: %s", ticker, e)

        capex = None
        nwc_change = None
        try:
            cf = t.cashflow
            if cf is not None and not cf.empty:
                cols = list(cf.columns)
                if cols:
                    latest = cf[cols[0]]
                    capex_raw = _to_num(latest.get("Capital Expenditure"))
                    if capex_raw is None:
                        capex_raw = _to_num(latest.get("Capital Expenditure Reported"))
                    if capex_raw is not None:
                        capex = abs(capex_raw)
                    nwc_raw = _to_num(latest.get("Change In Working Capital"))
                    if nwc_raw is None:
                        nwc_raw = _to_num(latest.get("Change In Other Working Capital"))
                    if nwc_raw is not None:
                        # yfinance reports the cash-flow sign; DCF expects the
                        # operating investment in working capital.
                        nwc_change = -nwc_raw
        except Exception as e:
            log.debug("yfinance cashflow failed for %s: %s", ticker, e)

        shares = _to_num(info.get("sharesOutstanding"))

        growth_est = None
        try:
            eg = getattr(t, "growth_estimates", None)
            if eg is not None and not eg.empty:
                if "+1y" in eg.index:
                    ge_row = eg.loc["+1y"]
                    if "mean" in ge_row.index and len(ge_row) > 0:
                        growth_est = _to_num(ge_row["mean"]) / 100.0
        except Exception:
            pass

        forward_pe = _to_num(info.get("forwardPE"))
        trailing_pe = _to_num(info.get("trailingPE"))
        beta = _to_num(info.get("beta"))
        market_cap = _to_num(info.get("marketCap"))
        ev = _to_num(info.get("enterpriseValue"))

        out.update({
            "info": {
                "ticker": ticker,
                "name": info.get("longName") or info.get("shortName"),
                "currency": info.get("currency", "USD"),
                "financial_currency": info.get("financialCurrency"),
                "market_cap": market_cap,
                "ev": ev,
                "trailing_pe": trailing_pe,
                "forward_pe": forward_pe,
                "beta": beta,
                "shares_outstanding": shares,
            },
            "revenue": revenue,
            "ebit": ebit,
            "da": da,
            "cash": cash,
            "debt": debt,
            "capex": capex,
            "nwc_change": nwc_change,
            "analyst_growth_1y": growth_est,
        })
    except Exception as e:
        log.warning("yfinance fetch failed for %s: %s", ticker, e)
    return out


def _yfinance_financials(ticker: str, timeout: float = 5.0) -> Dict[str, Any]:
    """带超时的 yfinance 抓取;超时或失败时返回空字典,让 fallback 表兜底。"""
    ticker = ticker.strip().upper()
    with _financial_lock:
        job = _financial_jobs.get(ticker)
        if job is None or (job[1].done() and time.monotonic() - job[0] > 300):
            # Bound queued work as well as workers when a provider is unresponsive.
            if sum(not value[1].done() for value in _financial_jobs.values()) >= 4:
                return {}
            job = (time.monotonic(), _financial_pool.submit(_yfinance_financials_raw, ticker))
            _financial_jobs[ticker] = job
    try:
        return job[1].result(timeout=timeout)
    except FutureTimeoutError:
        log.warning("yfinance fetch timed out for %s after %.1fs", ticker, timeout)
    except Exception as e:
        log.warning("yfinance fetch failed for %s: %s", ticker, e)
    return {}


def _to_num(v: Any) -> Optional[float]:
    if v is None:
        return None
    try:
        f = float(v)
        if f != f:
            return None
        return f
    except (TypeError, ValueError):
        return None


def _compute_wacc(beta: Optional[float], market_cap: Optional[float], debt: Optional[float],
                   risk_free: float = 0.04, erp: float = 0.05, cost_of_debt_pretax: float = 0.05,
                   tax_rate: float = 0.20) -> float:
    """自动计算 WACC(简单版本)。"""
    if beta is None:
        beta = 1.2
    cost_equity = risk_free + beta * erp
    after_tax_debt = cost_of_debt_pretax * (1 - tax_rate)
    mc = market_cap or 0.0
    d = debt or 0.0
    total = mc + d
    if total <= 0:
        return cost_equity
    we = mc / total
    wd = d / total
    return we * cost_equity + wd * after_tax_debt


def _pick_growth(base_growth: Optional[float], fallback_growth: Optional[float]) -> float:
    """优先使用分析师/收入 CAGR 等基本面 base 增长;无则回退到保守历史增长。"""
    g = base_growth if base_growth is not None else fallback_growth
    if g is None:
        return 0.06
    return max(0.02, min(0.40, g))


def build_default_assumptions(ticker: str) -> Dict[str, Any]:
    """基于真实财务数据生成 DCF 默认假设。失败时回退到 ticker-specific fallback 表。"""
    ticker = ticker.upper()
    # The user's maintained workbook takes precedence over remote financial
    # statements. This keeps the terminal aligned with the analyst's model
    # and makes startup fast because the workbook reader is cached.
    try:
        from app.services.excel_model_service import load_model, model_to_defaults

        excel_model = load_model(ticker)
        if excel_model and not excel_model.get("available"):
            return {
                "ticker": ticker, "available": False,
                "meta": {"source": "excel_model", "reason": excel_model.get("error", "Invalid workbook"),
                         "workbook_path": excel_model.get("workbook_path")},
            }
        if excel_model and excel_model.get("available"):
            # Do not block this local, cached endpoint on a second remote
            # quote request. The market endpoint refreshes the header price,
            # while /dcf/calculate obtains the live price for upside.
            return model_to_defaults(excel_model, {})
    except Exception as exc:
        log.warning("Excel model integration failed for %s: %s", ticker, exc)
        return {"ticker": ticker, "available": False,
                "meta": {"source": "excel_model", "reason": str(exc)}}
    # Static values are retained only as an explicitly inspectable demo
    # fixture; they must never be promoted to production DCF assumptions.
    fb: Dict[str, Any] = {}

    # 1) 市场数据(实时价格、market_cap)
    price = fb.get("current_price")
    market_cap = None
    ev_market = None
    beta_market = fb.get("beta")
    try:
        provider = get_market_data_provider()
        snap = provider.get_market_snapshot(ticker)
        p_market = _to_num(snap.get("price"))
        if p_market is not None:
            price = p_market
        market_cap = _to_num(snap.get("market_cap"))
        ev_market = _to_num(snap.get("ev"))
        b_market = _to_num(snap.get("beta"))
        if b_market is not None:
            beta_market = b_market
    except Exception as e:
        log.debug("market snapshot failed for %s: %s", ticker, e)

    # 2) 财务数据:yfinance 仅当无 fallback 表时尝试(fallback 表完整时直接用它,避免 yfinance 超时拖慢)
    fin: Dict[str, Any] = {}
    fin = _yfinance_financials(ticker, timeout=5.0)
    info = fin.get("info", {})
    financial_currency = info.get("financial_currency")
    quote_currency = info.get("currency", "USD")
    if (financial_currency and financial_currency != quote_currency) or (ticker == "PDD" and not financial_currency):
        return {"ticker": ticker, "available": False, "quote_currency": quote_currency,
                "currency": financial_currency,
                "meta": {"source": "yfinance", "reason": "Cross-currency statements require verified FX, ADS share basis and discount assumptions; use a linked workbook or explicit inputs"}}

    revenue = _to_num(fin.get("revenue"))
    ebit = _to_num(fin.get("ebit"))
    da = _to_num(fin.get("da"))
    capex = _to_num(fin.get("capex"))
    nwc_change = _to_num(fin.get("nwc_change"))
    cash = _to_num(fin.get("cash"))
    debt = _to_num(fin.get("debt"))
    historical_cagr = _to_num(fin.get("historical_cagr"))
    analyst_growth = _to_num(fin.get("analyst_growth_1y"))
    yf_shares = fin.get("info", {}).get("shares_outstanding")
    if yf_shares and yf_shares > 0:
        shares = yf_shares
    elif market_cap and price and price > 0:
        shares = market_cap / price
    else:
        shares = None

    ebit_margin = _safe_div(ebit, revenue)
    required = {
        "revenue": revenue,
        "ebit": ebit,
        "da": da,
        "capex": capex,
        "nwc_change": nwc_change,
        "cash": cash,
        "debt": debt,
        "shares": shares,
    }
    missing = [key for key, value in required.items() if value is None]
    if missing:
        return {
            "ticker": ticker,
            "available": False,
            "current_price": price,
            "currency": fin.get("info", {}).get("currency", "USD"),
            "balance_sheet": {
                "cash": cash,
                "investments": None,
                "debt": debt,
                "minority_interest": None,
                "market_cap": market_cap,
                "beta": beta_market,
            },
            "meta": {
                "source": "unavailable",
                "reason": f"Required actual fields unavailable: {', '.join(missing)}",
                "provider_attempted": "yfinance",
            },
        }
    if historical_cagr is None and analyst_growth is None:
        return {
            "ticker": ticker,
            "available": False,
            "current_price": price,
            "currency": fin.get("info", {}).get("currency", "USD"),
            "meta": {
                "source": "unavailable",
                "reason": "No historical or consensus revenue growth is available",
                "provider_attempted": "yfinance",
            },
        }
    capex_ratio = float(capex) / float(revenue)
    nwc_ratio = float(nwc_change) / float(revenue)
    revenue_cagr = _pick_growth(analyst_growth, historical_cagr)
    wacc = _compute_wacc(beta_market, market_cap, debt)
    terminal_growth = 0.03

    # 3) reverse-dcf 反推市场隐含增长率(让 base 估值接近现价)
    implied_growth = None
    implied_tgr = None
    if price and price > 0 and revenue and ebit_margin is not None and shares:
        try:
            from app.schemas.dcf import DCFAssumptionIn, DCFCalculateRequest
            from app.services.dcf_service import reverse_dcf
            req = DCFCalculateRequest(
                ticker=ticker,
                forecast_years=5,
                base_revenue=float(revenue),
                base_ebit=float(ebit),
                base_da=float(da or 0.0),
                base_capex=float(revenue * capex_ratio),
                base_nwc_change=float(revenue * nwc_ratio),
                currency="USD",
                unit="USD",
                assumptions=[
                    DCFAssumptionIn(key="revenue_cagr", value=float(revenue_cagr), source="user"),
                    DCFAssumptionIn(key="ebit_margin", value=float(ebit_margin), source="user"),
                    DCFAssumptionIn(key="terminal_growth", value=float(terminal_growth), source="user"),
                    DCFAssumptionIn(key="wacc", value=float(wacc), source="user"),
                    DCFAssumptionIn(key="diluted_shares", value=float(shares), source="user"),
                    DCFAssumptionIn(key="cash", value=float(cash), source="user"),
                    DCFAssumptionIn(key="debt", value=float(debt), source="user"),
                    DCFAssumptionIn(key="tax_rate", value=0.20, source="user"),
                    DCFAssumptionIn(key="da_pct_revenue", value=float(da / revenue), source="auto"),
                    DCFAssumptionIn(key="capex_pct_revenue", value=capex_ratio, source="auto"),
                    DCFAssumptionIn(key="nwc_pct_revenue", value=nwc_ratio, source="auto"),
                ],
            )
            rev = reverse_dcf(req, price=float(price))
            if isinstance(rev, dict) and rev.get("data_available"):
                implied_growth = float(rev.get("market_implied_revenue_cagr") or 0)
                implied_tgr = float(rev.get("market_implied_terminal_growth") or 0)
        except Exception as e:
            log.debug("reverse_dcf failed for %s: %s", ticker, e)

    # 成熟 DCF 模型不应把 base growth 反向锚定到当前股价(否则估值失去意义);
    # 仅把 reverse-dcf 的隐含增长/终增率作为 meta 参考,base 使用基本面假设。
    final_growth = revenue_cagr
    final_wacc = wacc
    final_tgr = terminal_growth

    base = {
        "wacc": final_wacc,
        "tgr": final_tgr,
        "growth": final_growth,
        "margin": ebit_margin,
        "rev": revenue / 1e9,
        "ebit": ebit / 1e9,
        "da": da / 1e9,
        "capex": capex / 1e9,
        "nwc": nwc_change / 1e9,
        "shares": shares,
        "currentPrice": price or 0.0,
    }
    # Bear/Bull 用相同的核心假设,只微调以让 DCF 引擎输出可用结果
    # (前端 computeCases 默认对 base intrinsic 套用 ±25-30% 作为 bear/bull 显示)
    bear = {**base}
    bull = {**base}

    cash_debt = {
        "cash": cash,
        "investments": 0.0,
        "debt": debt,
        "minority_interest": 0.0,
        "market_cap": market_cap,
        "beta": beta_market,
    }

    asm = {
        "wacc": wacc, "terminal_growth": terminal_growth, "revenue_cagr": revenue_cagr,
        "ebit_margin": ebit_margin, "tax_rate": 0.20,
        "da_pct_revenue": da / revenue, "capex_pct_revenue": capex / revenue,
        "nwc_pct_revenue": nwc_change / revenue, "diluted_shares": shares,
        "cash": cash, "debt": debt,
    }
    request_body = {
        "ticker": ticker, "currency": fin.get("info", {}).get("currency", "USD"), "unit": "raw",
        "forecast_years": 5, "model_type": "OPERATING",
        "discount_convention": "mid_year", "holding_projection_method": "compound",
        "base_revenue": revenue, "base_ebit": ebit, "base_da": da,
        "base_capex": capex, "base_nwc_change": nwc_change,
        "assumptions": [{"key": k, "value": v, "source": "auto"} for k, v in asm.items()],
    }
    try:
        from app.dcf.engine import run_dcf, validate_inputs
        from app.schemas.dcf import DCFCalculateRequest
        from app.services.dcf_service import _build_inputs
        inputs = _build_inputs(DCFCalculateRequest(**request_body), asm)
        validate_inputs(inputs)
        base_intrinsic = run_dcf(inputs).intrinsic_per_share
    except (ValueError, TypeError) as exc:
        return {"ticker": ticker, "available": False,
                "meta": {"source": "yfinance", "reason": str(exc)}}

    data_available = True
    return {
        "forecast_years": 5, "model_type": "OPERATING",
        "discount_convention": "mid_year", "holding_projection_method": "compound",
        "quote_currency": quote_currency, "dcf_request": request_body,
        "ticker": ticker,
        "available": data_available,
        "current_price": price,
        "currency": fin.get("info", {}).get("currency", "USD"),
        "assumptions": {"base": base, "bear": bear, "bull": bull},
        "base_intrinsic": base_intrinsic,
        "balance_sheet": cash_debt,
        "meta": {
            "source": "yfinance+market_provider",
            "historical_cagr": historical_cagr,
            "analyst_growth_1y": analyst_growth,
            "ebit_margin": ebit_margin,
            "wacc_auto": wacc,
            "market_cap": market_cap,
            "ev_market": ev_market,
            "implied_growth": implied_growth,
            "implied_tgr": implied_tgr,
        },
    }
