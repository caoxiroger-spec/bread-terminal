"""DCF 服务:将输入假设映射到 DCFInputs,执行计算,组装输出。"""
from __future__ import annotations

from dataclasses import replace
from math import isfinite
from statistics import median as statistical_median
from typing import Any, Dict, List, Optional

from app.dcf.engine import DCFInputs, run_dcf, validate_inputs
from app.dcf.scenarios import build_scenario_inputs
from app.dcf.wacc import WACCInputs, compute_wacc
from app.schemas.dcf import (
    DCFCalculateRequest,
    DCFResultOut,
    ScenarioResult,
    SensitivityRequest,
    SensitivityResult,
)


def _assumption_map(req) -> Dict[str, float]:
    chosen = {}
    for a in req.assumptions:
        if a.value is None:
            continue
        previous = chosen.get(a.key)
        if previous is None or a.is_override or not previous.is_override:
            chosen[a.key] = a
    result = {key: float(a.value) for key, a in chosen.items()}
    if any(not isfinite(value) for value in result.values()):
        raise ValueError("DCF assumptions must be finite numbers")
    # Explicit scalar overrides replace default year curves, but not explicit year overrides.
    for scalar, series in (
        ("revenue_cagr", "revenue_growth"), ("revenue_growth", "revenue_growth"),
        ("ebit_margin", "ebit_margin"), ("tax_rate", "tax_rate"),
        ("da_pct_revenue", "da_pct_revenue"), ("capex_pct_revenue", "capex_pct_revenue"),
        ("nwc_pct_revenue", "nwc_pct_revenue"),
    ):
        if scalar in chosen and chosen[scalar].is_override:
            for key, a in chosen.items():
                if key.startswith(series + "_y") and not a.is_override:
                    result.pop(key, None)
            if scalar == "revenue_growth":
                result["revenue_cagr"] = result[scalar]
    return result


def _wacc_detail(asm: Dict[str, float]) -> Dict[str, Any]:
    manual = asm.get("wacc_mode", 0) > 0
    detail = compute_wacc(WACCInputs(
        risk_free_rate=asm.get("risk_free_rate", 0.04),
        beta=asm.get("beta", 1.2),
        equity_risk_premium=asm.get("erp", 0.05),
        pre_tax_cost_of_debt=asm.get("pre_tax_cost_of_debt", 0.05),
        tax_rate=asm.get("tax_rate", 0.20),
        market_cap=asm.get("market_cap", 0.0),
        debt=asm.get("debt", 0.0),
        debt_weight=asm.get("debt_weight"),
    ))
    effective = asm.get("wacc_manual", asm.get("wacc")) if manual else asm.get("wacc")
    if manual and effective is None:
        raise ValueError("Manual WACC requires wacc_manual or wacc")
    if effective is not None:
        detail.update(wacc=effective, mode="manual" if manual else "input",
                      is_override=abs(effective - detail["wacc_calculated"]) > 1e-9)
    return detail


def _build_inputs(req: DCFCalculateRequest, asm: Dict[str, float]) -> DCFInputs:
    years = req.forecast_years
    if not 5 <= years <= 20:
        raise ValueError("forecast_years must be between 5 and 20")
    growth = []
    for i in range(years):
        fallback = asm.get("revenue_cagr", asm.get("revenue_growth", growth[-1] if growth else 0.0))
        growth.append(asm.get(f"revenue_growth_y{i+1}", fallback))

    def series(key):
        values = [asm.get(f"{key}_y{i+1}", asm.get(key)) for i in range(years)]
        return values if any(v is not None for v in values) else None

    return DCFInputs(
        base_revenue=req.base_revenue if req.base_revenue is not None else asm.get("base_revenue", 0.0),
        base_ebit=req.base_ebit if req.base_ebit is not None else asm.get("base_ebit", 0.0),
        base_da=req.base_da if req.base_da is not None else asm.get("base_da", 0.0),
        base_capex=req.base_capex if req.base_capex is not None else asm.get("base_capex", 0.0),
        base_nwc_change=req.base_nwc_change if req.base_nwc_change is not None else asm.get("base_nwc_change", 0.0),
        revenue_growth=growth,
        ebit_margin=asm.get("ebit_margin"),
        ebit_margin_series=series("ebit_margin"),
        tax_rate=asm.get("tax_rate", 0.20),
        tax_rate_series=series("tax_rate"),
        da_pct_revenue=asm.get("da_pct_revenue"),
        da_pct_revenue_series=series("da_pct_revenue"),
        capex_pct_revenue=asm.get("capex_pct_revenue"),
        capex_pct_revenue_series=series("capex_pct_revenue"),
        nwc_pct_revenue=asm.get("nwc_pct_revenue"),
        nwc_pct_revenue_series=series("nwc_pct_revenue"),
        non_operating_expense=asm.get("non_operating_expense", 0.0),
        wacc=_wacc_detail(asm)["wacc"],
        terminal_growth=asm.get("terminal_growth", 0.03),
        forecast_years=years,
        cash=asm.get("cash", 0.0),
        investments=asm.get("investments", 0.0),
        debt=asm.get("debt", 0.0),
        minority_interest=asm.get("minority_interest", 0.0),
        diluted_shares=asm.get("diluted_shares", 1.0),
        currency=(req.currency or "USD").upper(),
        model_type=req.model_type,
        discount_convention=req.discount_convention,
        holding_projection_method=req.holding_projection_method,
        operating_profit_base=asm.get("operating_profit_base"),
        portfolio_value=asm.get("portfolio_value", 0.0),
        holding_discount=asm.get("holding_discount", 0.0),
    )


def _to_scenario_result(
    scenario: str,
    out,
    price: Optional[float] = None,
    wacc: float = 0.0,
    terminal_growth: float = 0.0,
) -> ScenarioResult:
    upside = None
    if price and price > 0:
        upside = (out.intrinsic_per_share - price) / price * 100.0
    return ScenarioResult(
        scenario=scenario,
        ev=out.enterprise_value,
        equity_value=out.equity_value,
        intrinsic_per_share=out.intrinsic_per_share,
        terminal_value=out.terminal_value,
        upside=upside,
        fcff_series={f"y{i+1}": v for i, v in enumerate(out.fcff_series)},
        terminal_growth=terminal_growth,
        wacc=wacc,
    )



def _apply_scenario(inputs: DCFInputs, params) -> DCFInputs:
    if params is None:
        return inputs
    changes = {}
    for key in ("ebit_margin", "tax_rate", "wacc", "terminal_growth",
                "operating_profit_base", "portfolio_value", "holding_discount"):
        value = getattr(params, key)
        if value is not None:
            changes[key] = value
            if key in ("ebit_margin", "tax_rate"):
                changes[key + "_series"] = None
    if params.revenue_growth is not None:
        growth = list(inputs.revenue_growth)
        for key, value in params.revenue_growth.items():
            index = int(key.removeprefix("revenue_growth_").removeprefix("y")) - 1
            if not 0 <= index < inputs.forecast_years:
                raise ValueError(f"Scenario year outside forecast: {key}")
            growth[index] = value
        changes["revenue_growth"] = growth
    return replace(inputs, **changes)


def calculate(req: DCFCalculateRequest, price: Optional[float] = None) -> DCFResultOut:
    asm = _assumption_map(req)
    required = {"diluted_shares": asm.get("diluted_shares")}
    if req.model_type == "HOLDING":
        required.update(operating_profit_base=asm.get("operating_profit_base"),
                        portfolio_value=asm.get("portfolio_value"))
    else:
        required.update({key: getattr(req, key) if getattr(req, key) is not None else asm.get(key) for key in
                         ("base_revenue", "base_ebit", "base_da", "base_capex", "base_nwc_change")})
    missing = [key for key, value in required.items() if value is None]
    if missing:
        raise ValueError(f"Missing required DCF inputs: {', '.join(missing)}")
    if not 5 <= req.forecast_years <= 20:
        raise ValueError("forecast_years must be between 5 and 20")
    params = req.scenarios or {}
    inputs = _apply_scenario(_build_inputs(req, asm), params.get("base"))
    validate_inputs(inputs)
    scenario_inputs = build_scenario_inputs(inputs)
    out = DCFResultOut(
        ticker=req.ticker, currency=inputs.currency, unit=req.unit or "millions",
        forecast_years=inputs.forecast_years, model_type=inputs.model_type,
        discount_convention=inputs.discount_convention,
        holding_projection_method=inputs.holding_projection_method,
    )
    scenarios = {}
    if price is not None and (not isfinite(price) or price <= 0):
        price = None
    for name, trial in scenario_inputs.items():
        try:
            if name != "base":
                trial = _apply_scenario(trial, params.get(name))
            validate_inputs(trial)
            result = run_dcf(trial)
            if not result.valid:
                raise ValueError("Non-finite or invalid DCF result")
        except (ValueError, OverflowError) as exc:
            if name == "base":
                raise ValueError(str(exc)) from exc
            out.scenario_errors[name] = str(exc)
            continue
        scenarios[name] = result
        setattr(out, name, _to_scenario_result(name, result, price, trial.wacc, trial.terminal_growth))

    probs = {}
    for name in ("bear", "base", "bull"):
        specified = params.get(name)
        p = specified.probability if specified is not None else None
        probs[name] = p if p is not None else (getattr(req, "prob_" + name) or 0.0)
    if any(not isfinite(p) or p < 0 for p in probs.values()):
        raise ValueError("Scenario probabilities must be finite and nonnegative")
    prob_sum = sum(probs.values())
    normalized = abs(prob_sum - 1.0) < 1e-6
    note = None
    if prob_sum <= 0:
        probs = {"bear": 0.20, "base": 0.60, "bull": 0.20}
        prob_sum, normalized = 1.0, True
        note = "Zero probability sum reset to 20/60/20"
    elif not normalized:
        probs = {k: v / prob_sum for k, v in probs.items()}
        note = f"Probabilities normalized from sum {prob_sum:.4f}"
    if any(probs[name] > 0 and name not in scenarios for name in probs):
        note = "Weighted valuation unavailable: a positive-probability scenario is invalid"
    else:
        out.probability_weighted_intrinsic = sum(
            scenarios[name].intrinsic_per_share * p for name, p in probs.items() if p > 0
        )
    from app.schemas.dcf import DCFBridgeStep, ProbabilityWeighting
    out.probability_weighting = ProbabilityWeighting(
        probabilities=probs, normalized=normalized, sum=prob_sum,
        weighted_intrinsic=out.probability_weighted_intrinsic, note=note,
    )
    detail = _wacc_detail(asm)
    detail.update(wacc=inputs.wacc, is_override=abs(inputs.wacc - detail["wacc_calculated"]) > 1e-9)
    out.wacc_detail = detail
    base_out = scenarios["base"]
    steps = [
        ("PV of Explicit FCF", base_out.sum_pv_fcff),
        ("PV of Terminal Value", base_out.pv_terminal_value),
    ]
    if inputs.model_type == "HOLDING":
        steps += [("Portfolio Value", inputs.portfolio_value),
                  ("Enterprise Value", base_out.enterprise_value),
                  ("Holding Discount", -base_out.enterprise_value * inputs.holding_discount)]
    else:
        steps += [("Enterprise Value", base_out.enterprise_value),
                  ("Cash + Investments", inputs.cash + inputs.investments),
                  ("Debt", -inputs.debt), ("Minority Interest", -inputs.minority_interest)]
    steps += [("Equity Value", base_out.equity_value),
              ("Intrinsic / Share", base_out.intrinsic_per_share)]
    out.bridge = [DCFBridgeStep(label=label, value=value) for label, value in steps]
    cagr = None
    if inputs.model_type == "OPERATING" and base_out.revenue_series:
        cagr = (base_out.revenue_series[-1] / inputs.base_revenue) ** (1 / inputs.forecast_years) - 1
    margin = inputs.ebit_margin
    if margin is None and inputs.base_revenue:
        margin = inputs.base_ebit / inputs.base_revenue
    out.metrics = {
        "revenue_cagr": cagr,
        "ebit_margin": margin if inputs.model_type == "OPERATING" else None,
        "wacc": inputs.wacc, "terminal_growth": inputs.terminal_growth,
        "fcff_yield": base_out.fcf_yield, "ev_ebitda": base_out.ev_ebitda,
    }
    out.checks = {
        "wacc_gt_terminal_growth": inputs.wacc > inputs.terminal_growth,
        "intrinsic_positive": base_out.intrinsic_per_share > 0,
        "ev_positive": base_out.enterprise_value > 0,
        "dcf_valid": base_out.valid, "valid": base_out.valid,
    }
    return out



def sensitivity(req: SensitivityRequest) -> SensitivityResult:
    asm = _assumption_map(req)
    inputs = _build_inputs_base(asm, req.x_axis, req.y_axis, req)
    validate_inputs(inputs)
    grid = _build_sensitivity_grid(inputs, req.x_axis, req.y_axis, req.x_range, req.y_range)
    return SensitivityResult(
        currency=inputs.currency, forecast_years=inputs.forecast_years,
        model_type=inputs.model_type, discount_convention=inputs.discount_convention,
        x_axis=req.x_axis, y_axis=req.y_axis, x_values=req.x_range, y_values=req.y_range,
        grid=grid, base_intrinsic=run_dcf(inputs).intrinsic_per_share,
    )


def reverse_dcf(req: DCFCalculateRequest, price: Optional[float] = None):
    """Solve only bracketed roots, using the same model and discount convention."""
    asm = _assumption_map(req)
    target = price if price is not None else asm.get("current_price")
    if target is None or not isfinite(target) or target <= 0:
        return {"data_available": False, "error": "Positive same-currency current_price required"}
    inputs = _build_inputs(req, asm)
    validate_inputs(inputs)

    def solve(make_trial, lo, hi):
        def residual(value):
            out = run_dcf(make_trial(value))
            if not out.valid:
                raise ValueError("Invalid reverse DCF trial")
            return out.intrinsic_per_share - target
        flo, fhi = residual(lo), residual(hi)
        if abs(flo) <= target * 1e-6:
            return lo
        if abs(fhi) <= target * 1e-6:
            return hi
        if flo * fhi > 0:
            return None
        for _ in range(100):
            mid = (lo + hi) / 2
            fm = residual(mid)
            if abs(fm) <= target * 1e-6:
                return mid
            if flo * fm <= 0:
                hi = mid
            else:
                lo, flo = mid, fm
        return None

    cagr = solve(lambda value: replace(inputs, revenue_growth=[value] * inputs.forecast_years), -0.5, 2.0)
    g = solve(lambda value: replace(inputs, terminal_growth=value),
              -0.99, inputs.wacc - max(1e-8, abs(inputs.wacc) * 1e-6))
    return {
        "ticker": req.ticker, "currency": inputs.currency, "current_price": target,
        "market_implied_revenue_cagr": cagr,
        "market_implied_terminal_growth": g,
        "data_available": cagr is not None and g is not None,
        "reason": None if cagr is not None and g is not None else "Target is outside a search bracket",
        "method": "binary_search", "growth_curve": "flat_cagr",
    }


def cross_check(req, dcf_intrinsic: Optional[float] = None) -> Any:
    """运行多倍数交叉验证。"""
    from app.dcf.cross_check import CrossCheckInputs, run_cross_check

    inputs = CrossCheckInputs(
        current_price=req.current_price,
        diluted_shares=req.diluted_shares,
        forward_eps=req.forward_eps,
        forward_net_income=req.forward_net_income,
        base_ebitda=req.base_ebitda,
        forward_ebitda=req.forward_ebitda,
        forward_revenue=req.forward_revenue,
        trailing_revenue=req.trailing_revenue,
        cash=req.cash or 0.0,
        investments=req.investments or 0.0,
        debt=req.debt or 0.0,
        minority_interest=req.minority_interest or 0.0,
        pe_multiple=req.pe_multiple,
        ev_ebitda_multiple=req.ev_ebitda_multiple,
        ev_sales_multiple=req.ev_sales_multiple,
        ps_multiple=req.ps_multiple,
        fcf_yield_target=req.fcf_yield_target,
        dcf_intrinsic=req.dcf_intrinsic or dcf_intrinsic,
        dcf_equity_value=req.dcf_equity_value,
        dcf_fcff_terminal=req.dcf_fcff_terminal,
    )
    methods = run_cross_check(inputs)

    available = [m["implied_price"] for m in methods if m["data_available"] and m["implied_price"] is not None]
    median = None
    consensus = None
    if available:
        median = statistical_median(available)
        consensus = sum(available) / len(available)

    from app.schemas.dcf import CrossCheckMethod, CrossCheckResult
    return CrossCheckResult(
        ticker=req.ticker,
        currency=req.currency,
        current_price=req.current_price,
        methods=[CrossCheckMethod(**m) for m in methods],
        median_implied_price=median,
        consensus_implied_price=consensus,
    )


def scenario_matrix(req) -> Any:
    """构建三维情景矩阵(Revenue Growth × EBIT Margin × WACC)。"""
    asm = _assumption_map(req)
    base_inputs = _build_inputs(req, asm)
    validate_inputs(base_inputs)
    if base_inputs.model_type == "HOLDING":
        raise ValueError("EBIT-margin scenario matrix does not apply to HOLDING; use holding sensitivity axes")

    # 默认维度取值(若用户未提供)
    growth_vals = req.revenue_growth_values or [0.03, 0.08, 0.15]
    margin_vals = req.ebit_margin_values or [0.12, 0.20, 0.30]
    wacc_vals = req.wacc_values or [0.08, 0.09, 0.11]

    from app.dcf.scenario_matrix import MatrixDim, ScenarioMatrixInputs, build_scenario_matrix

    matrix_inputs = ScenarioMatrixInputs(
        base_inputs=base_inputs,
        growth_dim=MatrixDim("Revenue Growth", growth_vals, req.growth_probabilities),
        margin_dim=MatrixDim("EBIT Margin", margin_vals, req.margin_probabilities),
        wacc_dim=MatrixDim("WACC", wacc_vals, req.wacc_probabilities),
    )
    result = build_scenario_matrix(matrix_inputs)

    from app.schemas.dcf import MatrixCombination, MatrixStats, ScenarioMatrixResult
    return ScenarioMatrixResult(
        ticker=req.ticker,
        dimensions=result["dimensions"],
        total_combinations=result["total_combinations"],
        combinations=[MatrixCombination(**c) for c in result["combinations"]],
        stats=MatrixStats(**result["stats"]) if result["stats"] else None,
        probability_weighted_intrinsic=result["probability_weighted_intrinsic"],
    )


_SENSITIVITY_AXES = {
    "operating_profit_base",
    "portfolio_value",
    "holding_discount",
    "wacc",
    "terminal_growth",
    "revenue_growth",
    "ebit_margin",
    "tax_rate",
    "da_pct_revenue",
    "capex_pct_revenue",
    "nwc_pct_revenue",
}



def _build_inputs_base(asm: Dict[str, float], x_axis: str, y_axis: str,
                       req: Optional[SensitivityRequest] = None) -> DCFInputs:
    req = req or SensitivityRequest()
    required = ["diluted_shares"]
    required += (["operating_profit_base", "portfolio_value"] if req.model_type == "HOLDING" else
                 ["base_revenue", "base_ebit", "base_da", "base_capex", "base_nwc_change"])
    missing = [key for key in required if key not in asm]
    if missing:
        raise ValueError(f"Missing required sensitivity inputs: {', '.join(missing)}")
    if x_axis not in _SENSITIVITY_AXES or y_axis not in _SENSITIVITY_AXES:
        raise ValueError(f"Unsupported sensitivity axis: {x_axis} or {y_axis}")
    if x_axis == y_axis:
        raise ValueError("Sensitivity axes must be different")
    holding_axes = {"wacc", "terminal_growth", "revenue_growth",
                    "operating_profit_base", "portfolio_value", "holding_discount"}
    if req.model_type == "HOLDING" and not {x_axis, y_axis} <= holding_axes:
        raise ValueError("Operating-ratio sensitivity axes do not apply to HOLDING")
    if req.model_type == "OPERATING" and {x_axis, y_axis} & (holding_axes - {"wacc", "terminal_growth", "revenue_growth"}):
        raise ValueError("Holding sensitivity axes do not apply to OPERATING")
    years = req.forecast_years if req.forecast_years is not None else asm.get("forecast_years", 5)
    if not isfinite(years) or int(years) != years or not 5 <= years <= 20:
        raise ValueError("forecast_years must be an integer between 5 and 20")
    body = DCFCalculateRequest(
        forecast_years=int(years), currency=req.currency, model_type=req.model_type,
        discount_convention=req.discount_convention,
        holding_projection_method=req.holding_projection_method,
        **{key: asm.get(key) for key in
           ("base_revenue", "base_ebit", "base_da", "base_capex", "base_nwc_change")},
    )
    return _build_inputs(body, asm)


def _replace_sensitivity_axis(inputs: DCFInputs, axis: str, value: float) -> DCFInputs:
    if axis in {"operating_profit_base", "portfolio_value", "holding_discount"}:
        return replace(inputs, **{axis: value})
    if axis == "wacc":
        return replace(inputs, wacc=value)
    if axis == "terminal_growth":
        return replace(inputs, terminal_growth=value)
    if axis == "revenue_growth":
        return replace(inputs, revenue_growth=[value] * inputs.forecast_years)
    if axis == "ebit_margin":
        return replace(inputs, ebit_margin=value, ebit_margin_series=None)
    if axis == "tax_rate":
        return replace(inputs, tax_rate=value, tax_rate_series=None)
    if axis == "da_pct_revenue":
        return replace(inputs, da_pct_revenue=value, da_pct_revenue_series=None)
    if axis == "capex_pct_revenue":
        return replace(inputs, capex_pct_revenue=value, capex_pct_revenue_series=None)
    if axis == "nwc_pct_revenue":
        return replace(inputs, nwc_pct_revenue=value, nwc_pct_revenue_series=None)
    raise ValueError(f"Unsupported sensitivity axis: {axis}")


def _build_sensitivity_grid(
    inputs: DCFInputs,
    x_axis: str,
    y_axis: str,
    x_values: List[float],
    y_values: List[float],
) -> List[List[float]]:
    grid: List[List[float]] = []
    if not x_values or not y_values:
        raise ValueError("Sensitivity ranges cannot be empty")
    for y_value in y_values:
        row: List[float] = []
        for x_value in x_values:
            trial = _replace_sensitivity_axis(inputs, x_axis, float(x_value))
            trial = _replace_sensitivity_axis(trial, y_axis, float(y_value))
            validate_inputs(trial)
            if trial.wacc <= trial.terminal_growth:
                raise ValueError("Sensitivity ranges must keep WACC greater than terminal growth")
            result = run_dcf(trial)
            if not result.valid:
                raise ValueError("Sensitivity range produced an invalid DCF result")
            row.append(result.intrinsic_per_share)
        grid.append(row)
    return grid
