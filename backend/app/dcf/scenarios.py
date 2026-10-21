"""Bull / Base / Bear 三情景。

Base 使用用户/共识假设;Bear 更保守(增长低、利润率低、WACC 高、g 低);
Bull 更激进(增长高、利润率高、WACC 低、g 高)。三模型独立计算。
"""
from __future__ import annotations

from dataclasses import replace
from typing import Dict, List, Optional

from app.dcf.engine import DCFInputs, run_dcf


def build_scenarios(
    inputs: DCFInputs,
    bear_adjust: Optional[Dict[str, float]] = None,
    bull_adjust: Optional[Dict[str, float]] = None,
) -> Dict[str, dict]:
    """构建三情景 DCF。返回 {base,bull,bear} 各含计算结果。"""
    bear_adjust = bear_adjust or {}
    bull_adjust = bull_adjust or {}

    base = run_dcf(inputs)

    # Bear: 增长×0.5、WACC +1.5%、g -1.0%、EBIT Margin -30%
    bear_inputs = _adjust(
        inputs,
        growth_factor=0.5,
        wacc_delta=+0.015,
        g_delta=-0.010,
        margin_factor=0.7,
        **bear_adjust,
    )
    bear = run_dcf(bear_inputs)

    # Bull: 增长×1.5、WACC -1.5%、g +1.0%、EBIT Margin +30%
    bull_inputs = _adjust(
        inputs,
        growth_factor=1.5,
        wacc_delta=-0.015,
        g_delta=+0.010,
        margin_factor=1.3,
        **bull_adjust,
    )
    bull = run_dcf(bull_inputs)

    return {
        "base": base,
        "bear": bear,
        "bull": bull,
    }


def build_scenario_inputs(inputs: DCFInputs) -> Dict[str, DCFInputs]:
    return {
        "base": inputs,
        "bear": _adjust(inputs, 0.5, 0.015, -0.010, 0.7),
        "bull": _adjust(inputs, 1.5, -0.015, 0.010, 1.3),
    }


def _adjust(
    inputs: DCFInputs,
    growth_factor: float,
    wacc_delta: float,
    g_delta: float,
    margin_factor: float,
    **kwargs,
) -> DCFInputs:
    growth = [g * growth_factor for g in inputs.revenue_growth]
    wacc = inputs.wacc + wacc_delta
    terminal_growth = inputs.terminal_growth + g_delta

    def _scale_margin(m: float) -> float:
        return m * margin_factor

    margin = inputs.ebit_margin
    margin_series = inputs.ebit_margin_series
    if margin_series:
        margin_series = [_scale_margin(m) if m is not None else None for m in margin_series]
        if margin is not None:
            margin = _scale_margin(margin)
        elif inputs.base_revenue:
            margin = _scale_margin(inputs.base_ebit / inputs.base_revenue)
    elif margin is not None:
        margin = _scale_margin(margin)
    elif inputs.base_revenue:
        margin = _scale_margin(inputs.base_ebit / inputs.base_revenue)

    return replace(
        inputs,
        revenue_growth=growth,
        ebit_margin=margin,
        ebit_margin_series=margin_series,
        wacc=wacc,
        terminal_growth=terminal_growth,
    )
