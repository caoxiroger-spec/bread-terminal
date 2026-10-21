"""二维敏感性分析。

横轴: WACC
纵轴: Terminal Growth
每个格子: Intrinsic Value Per Share
"""
from __future__ import annotations

from dataclasses import replace
from typing import Dict, List

from app.dcf.engine import DCFInputs, run_dcf, validate_inputs


def build_sensitivity_grid(
    inputs: DCFInputs,
    wacc_range: List[float],
    g_range: List[float],
) -> Dict[str, object]:
    """遍历 WACC × Terminal Growth 组合,计算每个格子的每股内在价值。"""
    grid: List[List[float]] = []
    for g in g_range:
        row: List[float] = []
        for wacc in wacc_range:
            trial = replace(inputs, wacc=wacc, terminal_growth=g)
            validate_inputs(trial)
            result = run_dcf(trial)
            row.append(result.intrinsic_per_share)
        grid.append(row)

    return {
        "x_axis": "wacc",
        "y_axis": "terminal_growth",
        "x_values": wacc_range,
        "y_values": g_range,
        "grid": grid,
    }
