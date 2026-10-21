"""Scenario Matrix:三维情景矩阵。

对 Revenue Growth(收入增长)× EBIT Margin(营业利润率)× WACC 三个关键假设做网格扫描,
生成 100+ 组合,每个组合独立运行 DCF 得到每股内在价值,便于观察极端组合。

支持概率加权矩阵:对每个维度给出低/中/高取值及对应概率,输出加权期望价值。
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from itertools import product
from math import isfinite
from typing import Dict, List, Optional

from app.dcf.engine import DCFInputs, run_dcf


@dataclass
class MatrixDim:
    label: str
    values: List[float]
    # 低/中/高三个点各自对应的权重(用于加权期望),需与 values 长度一致或为 None
    probabilities: Optional[List[float]] = None


@dataclass
class ScenarioMatrixInputs:
    base_inputs: DCFInputs
    growth_dim: MatrixDim      # Revenue Growth
    margin_dim: MatrixDim      # EBIT Margin
    wacc_dim: MatrixDim        # WACC
    # terminal growth / forecast years 沿用 base_inputs


def build_scenario_matrix(inputs: ScenarioMatrixInputs) -> Dict[str, object]:
    """构建三维情景矩阵,返回所有组合的 DCF 结果与汇总统计。"""
    growth_vals = inputs.growth_dim.values
    margin_vals = inputs.margin_dim.values
    wacc_vals = inputs.wacc_dim.values

    # 三维组合
    combos: List[Dict[str, object]] = []
    for g, m, w in product(growth_vals, margin_vals, wacc_vals):
        trial = replace(
            inputs.base_inputs,
            revenue_growth=[g] * inputs.base_inputs.forecast_years,
            ebit_margin=m,
            ebit_margin_series=None,
            wacc=w,
        )
        out = run_dcf(trial)
        combos.append(
            {
                "revenue_growth": g,
                "ebit_margin": m,
                "wacc": w,
                "intrinsic_per_share": out.intrinsic_per_share if out.valid else None,
                "equity_value": out.equity_value if out.valid else None,
                "ev": out.enterprise_value if out.valid else None,
                "fcff_terminal": out.fcff_series[-1] if out.fcff_series else None,
                "valid": out.valid,
            }
        )

    # 汇总统计(仅对 valid 值)
    valid_values = [c["intrinsic_per_share"] for c in combos if c["valid"]]
    stats: Dict[str, object] = {}
    if valid_values:
        stats = {
            "min": min(valid_values),
            "max": max(valid_values),
            "mean": sum(valid_values) / len(valid_values),
            "median": sorted(valid_values)[len(valid_values) // 2],
            "p5": _percentile(sorted(valid_values), 0.05),
            "p25": _percentile(sorted(valid_values), 0.25),
            "p75": _percentile(sorted(valid_values), 0.75),
            "p95": _percentile(sorted(valid_values), 0.95),
            "count": len(valid_values),
        }

    # 概率加权期望
    weighted = _probability_weighted(inputs)

    return {
        "dimensions": {
            "revenue_growth": growth_vals,
            "ebit_margin": margin_vals,
            "wacc": wacc_vals,
        },
        "combinations": combos,
        "total_combinations": len(combos),
        "stats": stats,
        "probability_weighted_intrinsic": weighted,
    }


def _percentile(sorted_values: List[float], p: float) -> float:
    """简单线性插值分位数。"""
    if not sorted_values:
        return float("nan")
    if len(sorted_values) == 1:
        return sorted_values[0]
    k = (len(sorted_values) - 1) * p
    f = int(k)
    c = min(f + 1, len(sorted_values) - 1)
    return sorted_values[f] + (sorted_values[c] - sorted_values[f]) * (k - f)


def _probability_weighted(inputs: ScenarioMatrixInputs) -> Optional[Dict[str, object]]:
    """对每个维度做三点概率加权(低/中/高),返回加权期望价值。"""
    growth_dim = inputs.growth_dim
    margin_dim = inputs.margin_dim
    wacc_dim = inputs.wacc_dim

    # 需要每个维度有 exactly 3 个值且有概率
    if not all(len(d.values) == 3 for d in (growth_dim, margin_dim, wacc_dim)):
        return None
    probs_g = growth_dim.probabilities
    probs_m = margin_dim.probabilities
    probs_w = wacc_dim.probabilities
    if not probs_g or not probs_m or not probs_w:
        return None

    # 归一化概率
    def _norm(p: List[float]) -> List[float]:
        if len(p) != 3 or any(not isfinite(x) or x < 0 for x in p) or sum(p) <= 0:
            raise ValueError("Matrix probabilities require three finite nonnegative weights with a positive sum")
        s = sum(p)
        return [x / s for x in p] if s > 0 else [1 / 3] * 3

    pg, pm, pw = _norm(probs_g), _norm(probs_m), _norm(probs_w)

    # 组合加权
    weighted_value = 0.0
    all_weighted_valid = True
    combos: List[Dict[str, object]] = []
    for gi, g in enumerate(growth_dim.values):
        for mi, m in enumerate(margin_dim.values):
            for wi, w in enumerate(wacc_dim.values):
                weight = pg[gi] * pm[mi] * pw[wi]
                trial = replace(
                    inputs.base_inputs,
                    revenue_growth=[g] * inputs.base_inputs.forecast_years,
                    ebit_margin=m,
                    ebit_margin_series=None,
                    wacc=w,
                )
                out = run_dcf(trial)
                if out.valid:
                    weighted_value += out.intrinsic_per_share * weight
                elif weight > 0:
                    all_weighted_valid = False
                combos.append(
                    {
                        "revenue_growth": g,
                        "ebit_margin": m,
                        "wacc": w,
                        "weight": weight,
                        "intrinsic_per_share": out.intrinsic_per_share if out.valid else None,
                        "valid": out.valid,
                    }
                )

    return {
        "value": weighted_value if all_weighted_valid else None,
        "reason": None if all_weighted_valid else "A positive-probability combination is invalid",
        "weights": {
            "revenue_growth": {"values": growth_dim.values, "probabilities": probs_g},
            "ebit_margin": {"values": margin_dim.values, "probabilities": probs_m},
            "wacc": {"values": wacc_dim.values, "probabilities": probs_w},
        },
        "combinations": combos,
    }
