"""Export the effective DCF request without refetching or replacing its inputs."""
from __future__ import annotations

import os
from copy import deepcopy
from datetime import datetime, timezone
from math import isfinite
from typing import Any, Dict, List, Optional
from uuid import uuid4

from app.config import settings
from app.dcf.engine import DCFInputs, run_dcf, validate_inputs
from app.dcf.scenarios import build_scenario_inputs
from app.excel.audit import run_audit
from app.excel.builder import build_workbook
from app.excel.models import ExcelModel
from app.schemas.dcf import DCFCalculateRequest, DCFAssumptionIn, SensitivityRequest
from app.services import dcf_defaults, dcf_service, stock_news_service


_BASE_FIELDS = ("base_revenue", "base_ebit", "base_da", "base_capex", "base_nwc_change")
_REQUEST_FIELDS = (*_BASE_FIELDS, "forecast_years", "currency", "model_type",
                   "discount_convention", "holding_projection_method",
                   "prob_bear", "prob_base", "prob_bull")


def _build_request(ticker: str, defaults: Dict[str, Any], overrides: Dict[str, Any]):
    if not defaults.get("available") or not defaults.get("dcf_request"):
        reason = (defaults.get("meta") or {}).get("reason", "Lossless DCF defaults unavailable")
        raise ValueError(f"Cannot export {ticker}: {reason}")
    body = deepcopy(defaults["dcf_request"])
    body["ticker"] = ticker
    # Numeric inputs are raw currency amounts and raw shares. The export unit
    # is display-only and must never change the calculate request's units.
    if body.get("unit") != "raw":
        raise ValueError("DCF export requires raw-unit defaults")
    if "currency" in overrides and overrides["currency"] != body.get("currency"):
        raise ValueError("Export cannot relabel the source currency without verified FX conversion")
    for key in _REQUEST_FIELDS:
        if key in overrides:
            body[key] = overrides[key]
    entries = [DCFAssumptionIn(**item) for item in body.get("assumptions", [])]
    entries += [DCFAssumptionIn(key=key, value=value, source="user", is_override=True)
                for key, value in overrides.items() if key not in _REQUEST_FIELDS]
    if any(entry.value is not None and not isfinite(entry.value) for entry in entries):
        raise ValueError("DCF export assumptions must be finite numbers")
    body["assumptions"] = entries
    req = DCFCalculateRequest(**body)
    effective = dcf_service._assumption_map(req)
    # Persist only the effective curve, with its original provenance intact.
    chosen = {}
    for entry in entries:
        if entry.value is None or entry.key not in effective:
            continue
        previous = chosen.get(entry.key)
        if previous is None or entry.is_override or not previous.is_override:
            chosen[entry.key] = entry
    req.assumptions = [DCFAssumptionIn(key=key, value=value,
                                     source=chosen[key].source if key in chosen else "user",
                                     is_override=chosen[key].is_override if key in chosen else True,
                                     note=chosen[key].note if key in chosen else None)
                       for key, value in effective.items()]
    return req, effective


def _build_dcf_inputs(asm: Dict[str, float], req: DCFCalculateRequest) -> DCFInputs:
    return dcf_service._build_inputs(req, asm)


def _forecast_series(inputs: DCFInputs) -> Dict[str, Dict[str, float]]:
    validate_inputs(inputs)
    out = run_dcf(inputs)
    if not out.valid:
        raise ValueError("Invalid DCF forecast")

    def keyed(values):
        return {str(i + 1): float(v) for i, v in enumerate(values)}

    series = {"fcff": keyed(out.fcff_series), "pv_fcff": keyed(out.pv_fcffs),
              "discount_factor": keyed([(1 + inputs.wacc) ** -(i + 1 - (
                  0.5 if inputs.discount_convention == "mid_year" else 0))
                  for i in range(inputs.forecast_years)])}
    if inputs.model_type == "HOLDING":
        series["operating_profit"] = keyed(out.fcff_series)
        return series

    def yearly(key, i, fallback):
        curve = getattr(inputs, key + "_series")
        value = curve[i] if curve and i < len(curve) else None
        if value is None:
            value = getattr(inputs, key)
        return fallback if value is None else value

    revenue = out.revenue_series
    ebit = [r * yearly("ebit_margin", i, inputs.base_ebit / inputs.base_revenue)
            for i, r in enumerate(revenue)]
    taxes = [yearly("tax_rate", i, inputs.tax_rate) for i in range(len(revenue))]
    series.update(revenue=keyed(revenue), ebit=keyed(ebit), tax_rate=keyed(taxes),
                  ebit_after_tax=keyed([e * (1 - t) for e, t in zip(ebit, taxes)]))
    for field, ratio, base in [("da", "da_pct_revenue", inputs.base_da),
                               ("capex", "capex_pct_revenue", inputs.base_capex),
                               ("nwc_change", "nwc_pct_revenue", inputs.base_nwc_change)]:
        series[field] = keyed([r * yearly(ratio, i, base / r) for i, r in enumerate(revenue)])
    return series


def _build_scenario_series(asm, req):
    inputs = dcf_service._apply_scenario(_build_dcf_inputs(asm, req), (req.scenarios or {}).get("base"))
    series = {}
    for name, trial in build_scenario_inputs(inputs).items():
        try:
            if name != "base":
                trial = dcf_service._apply_scenario(trial, (req.scenarios or {}).get(name))
            series[name] = _forecast_series(trial)
        except (ValueError, OverflowError):
            if name == "base":
                raise
    return series


def build_model(
    ticker: str,
    scenario: str = "base",
    unit: str = "millions",
    assumptions: Optional[Dict[str, Any]] = None,
    sensitivity_x_range: Optional[List[float]] = None,
    sensitivity_y_range: Optional[List[float]] = None,
    x_posts: Optional[List[Dict[str, Any]]] = None,
    x_summary: Optional[Dict[str, Any]] = None,
) -> ExcelModel:
    ticker = stock_news_service.normalized_ticker(ticker)
    if scenario not in {"base", "bull", "bear"}:
        raise ValueError("Unsupported export scenario")
    if unit not in {"raw", "millions", "billions"}:
        raise ValueError("Unsupported export unit")
    defaults = dcf_defaults.build_default_assumptions(ticker)
    overrides = dict(assumptions or {})
    req, asm = _build_request(ticker, defaults, overrides)
    meta = defaults.get("meta") or {}
    linked = defaults.get("model") or {}
    source = meta.get("source", "dcf_defaults")
    # A linked workbook's price is already in valuation currency (PDD: CNY).
    # A USD quote must not be compared with a CNY intrinsic value.
    price_currency = defaults.get("currency") if source == "excel_model" else defaults.get("quote_currency")
    price = defaults.get("current_price")
    comparable_price = price if price_currency == req.currency else None
    result = dcf_service.calculate(req, price=comparable_price).model_dump()
    inputs = dcf_service._apply_scenario(_build_dcf_inputs(asm, req), (req.scenarios or {}).get("base"))
    validate_inputs(inputs)
    scenario_series = _build_scenario_series(asm, req)

    step = min(0.01, (inputs.wacc - inputs.terminal_growth) / 5,
               inputs.wacc / 5, (inputs.terminal_growth + 1) / 5)
    sens_asm = dict(asm)
    sens_asm.update({key: getattr(req, key) for key in _BASE_FIELDS if getattr(req, key) is not None})
    sens_req = SensitivityRequest(
        ticker=ticker, currency=inputs.currency, forecast_years=inputs.forecast_years,
        model_type=inputs.model_type, discount_convention=inputs.discount_convention,
        holding_projection_method=inputs.holding_projection_method,
        x_axis="wacc", y_axis="terminal_growth",
        x_range=sensitivity_x_range if sensitivity_x_range is not None else [inputs.wacc + i * step for i in (-2, -1, 0, 1, 2)],
        y_range=sensitivity_y_range if sensitivity_y_range is not None else [inputs.terminal_growth + i * step for i in (-2, -1, 0, 1, 2)],
        assumptions=[DCFAssumptionIn(key=k, value=v, source="auto") for k, v in sens_asm.items()],
    )
    sensitivity = dcf_service.sensitivity(sens_req).model_dump()

    try:
        news = stock_news_service.get_stock_news(ticker, days=7, limit=30)
    except Exception:
        news = {"data_available": False, "articles": [], "message": "Stock news unavailable"}

    base_year = linked.get("base_year") or meta.get("base_year")
    default_body = defaults["dcf_request"]
    base_data = {key.removeprefix("base_"): default_body.get(key) for key in _BASE_FIELDS}
    financials = [{"fiscal_year": base_year, "period": str(base_year) if base_year else "Model base",
                   "data": base_data, "source": source, "currency": req.currency}]
    effective = {**asm, **{key: getattr(req, key) for key in _REQUEST_FIELDS}}
    effective["wacc"] = inputs.wacc
    effective["terminal_growth"] = inputs.terminal_growth
    source_map = {item.key: item.source for item in req.assumptions}
    source_map.update({key: "user" if key in overrides else source for key in _REQUEST_FIELDS})
    sources = [{"category": "DCF inputs", "source": source,
                "note": meta.get("workbook_path") or meta.get("reason") or "dcf_defaults.dcf_request"},
               {"category": "Input overrides", "source": "user", "note": ", ".join(sorted(overrides))},
               {"category": "Stock News", "source": "stock_news_service",
                "note": news.get("message") or news.get("retrieved_at") or "Source and publication time in Stock News"}]
    sources += [{"category": "Model warning", "source": source, "note": warning}
                for warning in linked.get("warnings", [])]
    return ExcelModel(
        ticker=ticker, scenario=scenario, currency=req.currency, unit=unit,
        generated_at=datetime.now(timezone.utc).isoformat(),
        company={"ticker": ticker, "name": defaults.get("company_name") or ticker, "source": source},
        market={"price": price, "currency": price_currency, "source": source,
                "shares_outstanding": asm.get("diluted_shares"),
                "as_of": linked.get("last_modified"), "is_mock": False},
        financials=financials, assumptions=effective, assumption_sources=source_map,
        dcf_request=req.model_dump(), dcf_result=result, scenario_series=scenario_series,
        sensitivity=sensitivity, stock_news=news, sources=sources,
        cross_check={"currency": req.currency, "methods": [],
                     "message": "交叉验证所需的参考倍数未包含在 DCF 默认输入中。"},
    )


def _save(model: ExcelModel, output_dir: Optional[str]) -> Dict[str, Any]:
    audit = run_audit(model)
    model.audit = audit
    if audit["summary"]["fail"]:
        errors = [item["message"] for item in audit["items"] if item["status"] == "fail"]
        raise ValueError("DCF export audit failed: " + "; ".join(errors))
    wb = build_workbook(model)
    out_dir = output_dir or str(settings.export_dir())
    os.makedirs(out_dir, exist_ok=True)
    file_id = uuid4().hex
    filename = f"dcf_{model.ticker}_{model.scenario}_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{file_id[:8]}.xlsx"
    file_path = os.path.abspath(os.path.join(out_dir, filename))
    wb.save(file_path)
    return {"file_id": file_id, "file_path": file_path, "filename": filename,
            "sheets": wb.sheetnames, "audit": audit, "is_demo": model.is_demo()}


def generate(
    ticker: str, scenario: str = "base", unit: str = "millions",
    assumptions: Optional[Dict[str, Any]] = None, output_dir: Optional[str] = None,
    x_posts: Optional[List[Dict[str, Any]]] = None, x_summary: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    # Legacy X arguments remain accepted for the existing job/API contract;
    # neither valuation nor news collection uses X data or an X provider.
    return _save(build_model(ticker, scenario, unit, assumptions), output_dir)


def generate_from_model(model: ExcelModel, output_dir: Optional[str] = None) -> Dict[str, Any]:
    return _save(model, output_dir)
