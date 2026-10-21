"""WACC 计算模块。

    Ke   = Rf + β × ERP
    WACC = (E/(D+E)) × Ke + (D/(D+E)) × Kd × (1-T)
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass
class WACCInputs:
    # Cost of Equity 参数
    risk_free_rate: float  # Rf
    beta: float
    equity_risk_premium: float  # ERP
    # Cost of Debt
    pre_tax_cost_of_debt: float  # Kd
    # Tax
    tax_rate: float
    # 资本结构
    market_cap: float  # E
    debt: float  # D
    # 模式:auto=计算,manual=用户覆盖
    mode: str = "auto"
    wacc_manual: Optional[float] = None  # manual 模式下的用户指定值
    debt_weight: Optional[float] = None


def cost_of_equity(risk_free_rate: float, beta: float, erp: float) -> float:
    """Ke = Rf + β × ERP"""
    return risk_free_rate + beta * erp


def compute_wacc(inputs: WACCInputs) -> dict:
    """计算 WACC 及其中间量。

    支持两种模式:
      - auto(默认):由 Ke/Kd/资本结构计算得出。
      - manual:用户直接指定 WACC 值,仍保留计算值作对照。
    """
    ke = cost_of_equity(inputs.risk_free_rate, inputs.beta, inputs.equity_risk_premium)
    kd_after_tax = inputs.pre_tax_cost_of_debt * (1.0 - inputs.tax_rate)

    e = inputs.market_cap
    d = inputs.debt
    total = e + d
    if inputs.debt_weight is not None:
        if not 0 <= inputs.debt_weight <= 1:
            raise ValueError("debt_weight must be between 0 and 1")
        weight_d = inputs.debt_weight
        weight_e = 1 - weight_d
        wacc_calculated = weight_e * ke + weight_d * kd_after_tax
    elif total <= 0:
        wacc_calculated = ke  # 无杠杆情形
        weight_e = 1.0
        weight_d = 0.0
    else:
        weight_e = e / total
        weight_d = d / total
        wacc_calculated = weight_e * ke + weight_d * kd_after_tax

    mode = inputs.mode if inputs.mode in ("auto", "manual") else "auto"
    if mode == "manual" and inputs.wacc_manual is not None:
        wacc = inputs.wacc_manual
        is_override = abs(wacc - wacc_calculated) > 1e-9
    else:
        wacc = wacc_calculated
        is_override = False

    return {
        "mode": mode,
        "wacc": wacc,
        "wacc_calculated": wacc_calculated,
        "is_override": is_override,
        "cost_of_equity": ke,
        "cost_of_debt_after_tax": kd_after_tax,
        "weight_equity": weight_e,
        "weight_debt": weight_d,
        "risk_free_rate": inputs.risk_free_rate,
        "beta": inputs.beta,
        "erp": inputs.equity_risk_premium,
        "pre_tax_cost_of_debt": inputs.pre_tax_cost_of_debt,
        "tax_rate": inputs.tax_rate,
        "market_cap": inputs.market_cap,
        "debt": inputs.debt,
    }


def wacc_override_detected(wacc_manual: Optional[float], wacc_calculated: float) -> bool:
    """检测用户是否手动覆盖了 WACC。"""
    return wacc_manual is not None and abs(wacc_manual - wacc_calculated) > 1e-9
