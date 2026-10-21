"""Read the user's active Excel DCF workbooks.

The supported workbook templates provide assumptions and projection conventions.
Their valuation delegates to the same input adapter and engine as the API;
unsupported formulas fail closed instead of trusting stale Excel caches.
"""
from __future__ import annotations

import logging
import re
import threading
from contextlib import closing
from copy import deepcopy
from math import isfinite
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

from app.config import settings

log = logging.getLogger(__name__)

_CACHE: Dict[str, tuple[tuple[str, int, int], Dict[str, Any]]] = {}
_LOCK = threading.Lock()


def _number(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if isfinite(result) else None


def _text(value: Any) -> Optional[str]:
    if value is None:
        return None
    value = str(value).strip()
    return value or None


def _ticker_folder(ticker: str) -> str:
    return _canonical_ticker(ticker).replace(".", "_")


def _canonical_ticker(ticker: str) -> str:
    ticker = ticker.strip().upper()
    return "BRK.B" if ticker in {"BRK_B", "BRK-B"} else ticker


def _workbook_path(ticker: str) -> Optional[Path]:
    if not settings.excel_model_enabled:
        return None
    root = settings.excel_model_dir()
    folder = _ticker_folder(ticker)
    directory = root / folder
    if not directory.is_dir():
        return None
    active = directory / f"DCF_{folder}_估值模型.xlsx"
    if active.is_file():
        return active
    # The root workbook is the active version.  Ignore monitor backups and
    # the pre_* snapshots so an old workbook cannot silently win.
    candidates = [p for p in directory.glob("DCF_*.xlsx") if "_pre_" not in p.name.lower()]
    if not candidates:
        return None
    exact = [p for p in candidates if p.stem.lower().startswith(f"dcf_{folder.lower()}_")]
    return sorted(exact or candidates, key=lambda p: p.stat().st_mtime, reverse=True)[0]


def _sheet(wb: Any, index: int) -> Any:
    try:
        return wb.worksheets[index]
    except (IndexError, AttributeError):
        return None


def _cell(ws: Any, address: str, numeric: bool = True) -> Any:
    if ws is None:
        return None
    try:
        value = ws[address].value
    except (KeyError, TypeError):
        return None
    return _number(value) if numeric else value


def _forecast_non_operating(income: Any, formula_income: Any) -> float:
    """利息及其他非经营(净)在预测期的取值,与工作簿 利润表!G10 同口径。

    模板写法是 G10=F10(基准年常数延续)或 G10=0(如 PDD 不延续);
    其它写法无法用引擎复现,直接拒绝而不是算出一个看似合理的值。
    """
    forecast = _cell(formula_income, "G10", numeric=False)
    if forecast is None:
        return 0.0
    if isinstance(forecast, str) and forecast.startswith("="):
        if forecast.replace("$", "").replace(" ", "").upper() != "=F10":
            raise ValueError("Unsupported non-operating forecast formula in 利润表!G10")
        return _cell(income, "F10") or 0.0
    value = _number(forecast)
    if value is None:
        raise ValueError("利润表!G10 must be a number or =F10")
    return value


def _wacc(values: Dict[str, Optional[float]]) -> Optional[float]:
    rf = values.get("risk_free_rate")
    erp = values.get("erp")
    beta = values.get("beta")
    kd = values.get("cost_of_debt")
    debt_weight = values.get("debt_weight")
    tax = values.get("tax_rate")
    if None in (rf, erp, beta, kd, debt_weight, tax):
        return None
    ke = rf + beta * erp
    return ke * (1.0 - debt_weight) + kd * (1.0 - tax) * debt_weight



def model_to_request(model: Dict[str, Any]) -> Dict[str, Any]:
    """Canonical request: raw model-currency amounts and raw shares/ADS."""
    a = model["assumptions"]
    for key in ("wacc", "terminal_growth", "shares_100m"):
        if _number(a.get(key)) is None:
            raise ValueError(f"Missing or non-finite workbook assumption: {key}")
    holding = model["model_type"] == "HOLDING"
    rev = _number(model["historical"].get("base_revenue_100m"))
    rev = rev * 1e8 if rev is not None else 0.0
    non_operating = _number(model["historical"].get("non_operating_expense_100m")) or 0.0
    asm = {
        "non_operating_expense": non_operating * 1e8 if not holding else None,
        "wacc": a.get("wacc"), "terminal_growth": a.get("terminal_growth"),
        "diluted_shares": float(a["shares_100m"]) * 1e8,
        "tax_rate": a.get("tax_rate"), "ebit_margin": a.get("ebit_margin"),
        "da_pct_revenue": a.get("da_pct_revenue"),
        "capex_pct_revenue": a.get("capex_pct_revenue"),
        "nwc_pct_revenue": a.get("nwc_pct_revenue"),
        "risk_free_rate": a.get("risk_free_rate"), "erp": a.get("erp"),
        "beta": a.get("beta"), "pre_tax_cost_of_debt": a.get("cost_of_debt"),
        "debt_weight": a.get("debt_weight"),
    }
    asm.update({f"revenue_growth_y{i+1}": g for i, g in enumerate(a["growth"])})
    if holding:
        asm.update(
            operating_profit_base=float(a["operating_profit_base_100m"]) * 1e8,
            portfolio_value=float(a["portfolio_value_100m"]) * 1e8,
            holding_discount=a["holding_discount"],
        )
    else:
        net_debt = float(a["net_debt_100m"]) * 1e8
        asm.update(cash=max(0.0, -net_debt), debt=max(0.0, net_debt))
    return {
        "ticker": model["ticker"], "currency": model["currency"], "unit": "raw",
        "forecast_years": 5, "model_type": model["model_type"],
        "discount_convention": "mid_year",
        "holding_projection_method": model.get("holding_projection_method", "compound"),
        "base_revenue": rev,
        "base_ebit": rev * float(a.get("ebit_margin") or 0.0),
        "base_da": rev * float(a.get("da_pct_revenue") or 0.0),
        "base_capex": rev * float(a.get("capex_pct_revenue") or 0.0),
        "base_nwc_change": rev * float(a.get("nwc_pct_revenue") or 0.0),
        "assumptions": [{"key": key, "value": value, "source": "auto"}
                        for key, value in asm.items() if value is not None],
    }


def _calc_valuation(model: Dict[str, Any]) -> Dict[str, Any]:
    from app.dcf.engine import run_dcf, validate_inputs
    from app.schemas.dcf import DCFCalculateRequest
    from app.services.dcf_service import _assumption_map, _build_inputs

    try:
        if model["model_type"] == "OPERATING":
            for key in ("ebit_margin", "tax_rate", "da_pct_revenue", "capex_pct_revenue", "nwc_pct_revenue"):
                if model["assumptions"].get(key) is None:
                    raise ValueError(f"Missing operating assumption: {key}")
        req = DCFCalculateRequest(**model_to_request(model))
        inputs = _build_inputs(req, _assumption_map(req))
        validate_inputs(inputs)
        out = run_dcf(inputs)
        if not out.valid:
            raise ValueError("Invalid workbook valuation")
    except (ValueError, TypeError, KeyError, OverflowError) as exc:
        return {"data_available": False, "reason": str(exc)}
    price = _number(model["assumptions"].get("model_current_price"))
    return {
        "data_available": True,
        "enterprise_value_100m": out.enterprise_value / 1e8,
        "equity_value_100m": out.equity_value / 1e8,
        "pv_explicit_100m": out.sum_pv_fcff / 1e8,
        "pv_terminal_100m": out.pv_terminal_value / 1e8,
        "terminal_value_100m": out.terminal_value / 1e8,
        "forecast_fcf_100m": [f / 1e8 for f in out.fcff_series],
        "intrinsic_per_share": out.intrinsic_per_share,
        "model_upside": out.intrinsic_per_share / price - 1 if price is not None and price > 0 else None,
    }


def _read_uncached(ticker: str, path: Path) -> Dict[str, Any]:
    from openpyxl import load_workbook

    with closing(load_workbook(path, data_only=True, read_only=True)) as data_wb, \
            closing(load_workbook(path, data_only=False, read_only=True)) as formula_wb:
        return _parse_workbooks(ticker, path, data_wb, formula_wb)


def _parse_workbooks(ticker: str, path: Path, data_wb: Any, formula_wb: Any) -> Dict[str, Any]:
    assumption = _sheet(data_wb, 1)
    income = _sheet(data_wb, 2)
    formula_assumption = _sheet(formula_wb, 1)
    formula_income = _sheet(formula_wb, 2)

    raw_type = _text(_cell(assumption, "B40", numeric=False)) or "OPERATING"
    model_type = raw_type.upper()
    if model_type not in {"OPERATING", "HOLDING"}:
        raise ValueError(f"Unsupported workbook model type: {raw_type}")
    values: Dict[str, Optional[float]] = {
        "tax_rate": _cell(assumption, "B18"),
        "da_pct_revenue": _cell(assumption, "B19"),
        "capex_pct_revenue": _cell(assumption, "B20"),
        "nwc_pct_revenue": _cell(assumption, "B21"),
        "risk_free_rate": _cell(assumption, "B25"),
        "erp": _cell(assumption, "B26"),
        "beta": _cell(assumption, "B27"),
        "cost_of_debt": _cell(assumption, "B29"),
        "debt_weight": _cell(assumption, "B30"),
    }
    wacc_formula = _cell(formula_assumption, "B31", numeric=False)
    if isinstance(wacc_formula, str) and wacc_formula.startswith("="):
        if wacc_formula.replace("$", "").replace(" ", "").upper() != "=B28*(1-B30)+B29*(1-B18)*B30":
            raise ValueError("Unsupported WACC formula; cannot safely use a cached value")
        wacc = _wacc(values)
    else:
        wacc = _number(wacc_formula)
    growth = [_cell(assumption, f"B{i}") for i in range(5, 10)]
    growth = [float(value) for value in growth if value is not None]
    if len(growth) != 5:
        raise ValueError("Excel model must contain five growth assumptions in B5:B9")
    gross_margin = _cell(assumption, "B12")
    rd_pct = _cell(assumption, "B13")
    sga_pct = _cell(assumption, "B14")
    ebit_margin = _cell(assumption, "B15")
    margin_formula = _cell(formula_assumption, "B15", numeric=False)
    if isinstance(margin_formula, str) and margin_formula.startswith("="):
        if margin_formula.replace("$", "").replace(" ", "").upper() != "=B12-B13-B14":
            raise ValueError("Unsupported EBIT margin formula; cannot safely use a cached value")
        ebit_margin = None
    if ebit_margin is None and None not in (gross_margin, rd_pct, sga_pct):
        ebit_margin = gross_margin - rd_pct - sga_pct
    values.update({"gross_margin": gross_margin, "rd_pct": rd_pct, "sga_pct": sga_pct})
    values["wacc"] = wacc
    values["terminal_growth"] = _cell(assumption, "B34")
    values["model_current_price"] = _cell(assumption, "B37")
    values["shares_100m"] = _cell(assumption, "B38")
    values["net_debt_100m"] = _cell(assumption, "B39")
    values["portfolio_value_100m"] = _cell(assumption, "B42")
    values["operating_profit_base_100m"] = _cell(assumption, "B43")
    values["holding_discount"] = _cell(assumption, "B44")

    heading = str(_cell(_sheet(formula_wb, 0), "A2", numeric=False) or "")
    currency_match = re.search(r"币种\s*[:：]\s*(人民币|美元|CNY|USD)", heading, re.I)
    if not currency_match:
        raise ValueError("Workbook currency must be declared in summary A2")
    currency = "CNY" if currency_match.group(1).upper() in {"人民币", "CNY"} else "USD"
    warnings = []
    projection_method = "compound"
    if model_type == "HOLDING":
        dcf_sheet = _sheet(formula_wb, 5)
        formulas = [str(_cell(dcf_sheet, f"{col}9", numeric=False)).replace("'", "").replace("$", "").replace(" ", "") for col in "BCDEF"]
        expected = ["=估值假设!B43"] + [f"=B9*(1+估值假设!B{i})" for i in range(5, 9)]
        compound = ["=估值假设!B43*(1+估值假设!B5)"] + [f"={col}9*(1+估值假设!B{i})" for col, i in zip("BCDE", range(6, 10))]
        if formulas == expected:
            projection_method = "base_relative"
            warnings.append("BRK workbook B9:F9 uses first-year base and non-compounding growth_y1:y4; growth_y5 is unused. This differs from the monitor's compound projection.")
        elif formulas != compound:
            raise ValueError("Unsupported HOLDING projection formulas in DCF B9:F9")
    model: Dict[str, Any] = {
        "ticker": ticker.upper(),
        "available": True,
        "workbook_path": str(path),
        "workbook_name": path.name,
        "last_modified": datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).isoformat(),
        "sheet_names": list(formula_wb.sheetnames),
        "model_type": model_type,
        "forecast_years": 5,
        "discount_convention": "mid_year",
        "holding_projection_method": projection_method,
        "currency": currency,
        "unit_label": "亿人民币" if currency == "CNY" else "亿美元",
        "assumptions": {
            "growth": growth,
            "gross_margin": gross_margin,
            "rd_pct": rd_pct,
            "sga_pct": sga_pct,
            "ebit_margin": ebit_margin,
            **values,
        },
        "historical": {
            "base_year": _text(_cell(income, "F3", numeric=False)),
            "base_revenue_100m": _cell(income, "F4"),
            "non_operating_expense_100m": _forecast_non_operating(income, formula_income),
        },
        "audit": {
            "warnings": warnings,
            "source": "excel_model",
            "source_type": "user_workbook",
            "formula_examples": {
                "wacc": _cell(formula_assumption, "B31", numeric=False),
                "ebit_margin": _cell(formula_assumption, "B15", numeric=False),
            },
        },
    }
    model["valuation"] = _calc_valuation(model)
    if not model["valuation"]["data_available"]:
        model.update(available=False, error=model["valuation"]["reason"])
    return model


def load_model(ticker: str) -> Optional[Dict[str, Any]]:
    """Return the active workbook model, cached by file modification time."""
    ticker = _canonical_ticker(ticker)
    path = _workbook_path(ticker)
    if path is None:
        return None
    try:
        stat = path.stat()
        stamp = (str(path.resolve()), stat.st_mtime_ns, stat.st_size)
    except OSError:
        return None
    with _LOCK:
        cached = _CACHE.get(ticker)
        if cached and cached[0] == stamp:
            return deepcopy(cached[1])
    try:
        model = _read_uncached(ticker, path)
    except Exception as exc:
        log.warning("Excel model read failed for %s: %s", ticker, exc)
        return {"ticker": ticker, "available": False, "workbook_path": str(path), "error": str(exc)}
    with _LOCK:
        _CACHE[ticker] = (stamp, deepcopy(model))
    return model


def list_models() -> list[Dict[str, Any]]:
    root = settings.excel_model_dir()
    if not root.is_dir() or not settings.excel_model_enabled:
        return []
    output = []
    for directory in sorted(p for p in root.iterdir() if p.is_dir()):
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9.\-]{0,15}", _canonical_ticker(directory.name)):
            continue
        model = load_model(directory.name)
        if model and model.get("available"):
            output.append({
                "ticker": model["ticker"],
                "workbook_name": model["workbook_name"],
                "workbook_path": model["workbook_path"],
                "last_modified": model["last_modified"],
                "model_type": model["model_type"],
                "currency": model["currency"],
                "valuation": model.get("valuation", {}),
            })
    return output



def model_to_defaults(model: Dict[str, Any], market: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Legacy display fields plus a lossless calculate request."""
    if not model.get("valuation", {}).get("data_available"):
        raise ValueError(model.get("valuation", {}).get("reason", "Workbook valuation unavailable"))
    a = model["assumptions"]
    req = model_to_request(model)
    base = {
        "wacc": a["wacc"], "tgr": a["terminal_growth"],
        "growth": a["growth"][0], "growth_years": list(a["growth"]),
        "tax_rate": a["tax_rate"], "margin": a["ebit_margin"],
        "rev": req["base_revenue"] / 1e9, "ebit": req["base_ebit"] / 1e9,
        "da": req["base_da"] / 1e9, "capex": req["base_capex"] / 1e9,
        "nwc": req["base_nwc_change"] / 1e9,
        "shares": float(a["shares_100m"]) * 1e8,
        "currentPrice": a["model_current_price"],
    }
    holding = model["model_type"] == "HOLDING"
    if holding:
        base.update(operating_profit_base=float(a["operating_profit_base_100m"]) * 1e8,
                    portfolio_value=float(a["portfolio_value_100m"]) * 1e8,
                    holding_discount=a["holding_discount"])
    scenarios = {"base": base}
    for name, gf, mf, wd, gd in [("bear", 0.5, 0.7, 0.015, -0.01), ("bull", 1.5, 1.3, -0.015, 0.01)]:
        scenarios[name] = {
            **base, "growth": base["growth"] * gf,
            "growth_years": [g * gf for g in base["growth_years"]],
            "margin": base["margin"] if holding else base["margin"] * mf,
            "wacc": base["wacc"] + wd, "tgr": base["tgr"] + gd,
        }
    asm = {item["key"]: item["value"] for item in req["assumptions"]}
    market = market or {}
    live_price = _number(market.get("price"))
    same_currency = market.get("currency") == model["currency"]
    price = live_price if same_currency and live_price is not None and live_price > 0 else a["model_current_price"]
    for scenario in scenarios.values():
        scenario["currentPrice"] = price
    metadata = {key: req[key] for key in
                ("forecast_years", "model_type", "discount_convention", "holding_projection_method", "currency")}
    return {
        "ticker": model["ticker"], "available": True, **metadata,
        "quote_currency": "USD", "current_price": price, "dcf_request": req,
        "assumptions": scenarios,
        "base_intrinsic": model["valuation"]["intrinsic_per_share"],
        "balance_sheet": {
            "cash": asm.get("cash", 0.0), "investments": 0.0, "debt": asm.get("debt", 0.0),
            "minority_interest": 0.0,
            "market_cap": _number(market.get("market_cap")) if same_currency else None,
            "beta": a.get("beta"),
        },
        "model": {
            "workbook_name": model["workbook_name"], "workbook_path": model["workbook_path"],
            "last_modified": model["last_modified"], **metadata,
            "unit_label": model["unit_label"], "base_year": model["historical"].get("base_year"),
            "tax_rate": a.get("tax_rate"), "shares_100m": a.get("shares_100m"),
            "net_debt_100m": a.get("net_debt_100m"), "valuation": model["valuation"],
            "warnings": model.get("audit", {}).get("warnings", []),
        },
        "meta": {
            "source": "excel_model", "source_type": "user_workbook",
            "provider_attempted": "excel_model", "workbook_path": model["workbook_path"],
            "model_type": model["model_type"], "model_current_price": a["model_current_price"],
            "tax_rate": a.get("tax_rate"), "wacc_auto": a.get("wacc"),
            "base_year": model["historical"].get("base_year"),
            "live_market_price": live_price, "live_market_currency": market.get("currency"),
        },
    }
