"""标准 FCFF DCF 引擎(纯函数,无副作用,可单元测试)。

公式参照:
    PBT      = EBIT - NonOperatingExpense   (利息及其他非经营(净),按基准年常数延续,默认 0)
    NOPAT    = PBT × (1 - TaxRate)
    FCFF     = NOPAT + D&A - Capex - ΔNWC
    DF(t)    = 1 / (1 + WACC)^t
    PV(FCFF) = FCFF_t × DF(t)
    FCF_{n+1}= FCF_n × (1 + g)
    TV       = FCF_{n+1} / (WACC - g)
    EV       = Σ PV(FCFF) + PV(TV)
    Equity   = EV + Cash + Investments - Debt - MinorityInterest
    Intrinsic/share = Equity / DilutedShares
"""
from __future__ import annotations

from dataclasses import dataclass, field
from math import isfinite
from typing import Dict, List, Optional


@dataclass
class DCFInputs:
    """DCF 计算的输入假设。所有值使用纯数字(单位一致,如 USD millions)。"""

    # 基准年数据
    base_revenue: float
    base_ebit: float
    base_da: float
    base_capex: float
    base_nwc_change: float

    # 预测假设
    revenue_growth: List[float] = field(default_factory=list)  # 逐年增长率,长度=forecast_years
    ebit_margin: Optional[float] = None  # 若为 None,则按 base_ebit/base_revenue 推算
    ebit_margin_series: Optional[List[float]] = None  # 逐年 EBIT Margin,优先级高于 ebit_margin
    tax_rate: float = 0.20
    da_pct_revenue: Optional[float] = None  # D&A 占收入比(可选)
    da_pct_revenue_series: Optional[List[float]] = None
    capex_pct_revenue: Optional[float] = None
    capex_pct_revenue_series: Optional[List[float]] = None
    nwc_pct_revenue: Optional[float] = None
    nwc_pct_revenue_series: Optional[List[float]] = None
    # 利息及其他非经营(净),与原工作簿 利润表!行10 同口径:正数为费用,从 EBIT 扣除后再计税;
    # 预测期按基准年常数延续(工作簿 G10=F10)。0 即退化为标准 FCFF。
    non_operating_expense: float = 0.0

    # 估值参数
    wacc: float = 0.09
    terminal_growth: float = 0.03
    forecast_years: int = 5

    # 股权调整
    cash: float = 0.0
    investments: float = 0.0
    debt: float = 0.0
    minority_interest: float = 0.0
    diluted_shares: float = 1.0

    currency: str = "USD"
    model_type: str = "OPERATING"
    discount_convention: str = "year_end"
    operating_profit_base: Optional[float] = None
    portfolio_value: float = 0.0
    holding_discount: float = 0.0
    holding_projection_method: str = "compound"
    tax_rate_series: Optional[List[float]] = None


def validate_inputs(inputs: DCFInputs) -> None:
    """Reject invalid assumptions without modifying rates or cash flows."""
    for key, value in vars(inputs).items():
        values = value if isinstance(value, list) else [value]
        if any(isinstance(v, (int, float)) and not isfinite(v) for v in values):
            raise ValueError(f"{key} must contain finite numbers")
    if not 1 <= inputs.forecast_years <= 20:
        raise ValueError("forecast_years must be between 1 and 20")
    if inputs.wacc <= 0 or not -1 < inputs.terminal_growth < inputs.wacc:
        raise ValueError("WACC must be positive and greater than terminal growth (g > -1)")
    if inputs.diluted_shares <= 0:
        raise ValueError("diluted_shares must be positive")
    if inputs.model_type not in {"OPERATING", "HOLDING"}:
        raise ValueError("Unsupported model_type")
    if inputs.discount_convention not in {"mid_year", "year_end"}:
        raise ValueError("Unsupported discount_convention")
    if any(g <= -1 for g in inputs.revenue_growth):
        raise ValueError("Growth rates must be greater than -1")
    if inputs.model_type == "HOLDING":
        if inputs.operating_profit_base is None:
            raise ValueError("HOLDING requires operating_profit_base")
        if not 0 <= inputs.holding_discount < 1 or inputs.portfolio_value < 0:
            raise ValueError("Invalid holding_discount or portfolio_value")
        if inputs.holding_projection_method not in {"compound", "base_relative"}:
            raise ValueError("Unsupported holding_projection_method")
        if any((inputs.cash, inputs.investments, inputs.debt, inputs.minority_interest)):
            raise ValueError("HOLDING uses portfolio_value; separate balance adjustments would double count")
    elif inputs.base_revenue <= 0:
        raise ValueError("base_revenue must be positive")
    if any(t is not None and not 0 <= t <= 1 for t in [inputs.tax_rate, *(inputs.tax_rate_series or [])]):
        raise ValueError("Tax rates must be between 0 and 1")


def compute_nopat(ebit: float, tax_rate: float) -> float:
    """NOPAT = EBIT × (1 - TaxRate)"""
    return ebit * (1.0 - tax_rate)


def compute_fcff(
    ebit: float,
    tax_rate: float,
    da: float,
    capex: float,
    nwc_change: float,
) -> float:
    """FCFF = NOPAT + D&A - Capex - ΔNWC"""
    nopat = compute_nopat(ebit, tax_rate)
    return nopat + da - capex - nwc_change


def discount_factor(wacc: float, t: float) -> float:
    """DF = 1 / (1 + WACC)^t"""
    return 1.0 / ((1.0 + wacc) ** t)


def compute_terminal_value(last_fcff: float, wacc: float, terminal_growth: float) -> float:
    """TV = FCF_{n+1} / (WACC - g),FCF_{n+1} = FCF_n × (1+g)"""
    if wacc <= terminal_growth:
        # 无界 TV,返回 NaN 并在上层标记
        return float("nan")
    fcff_next = last_fcff * (1.0 + terminal_growth)
    return fcff_next / (wacc - terminal_growth)


def _pad_series(values: List[float], target_len: int, fill_value: float) -> List[float]:
    """把序列补齐到目标长度;为空时用 fill_value 起步。"""
    if target_len <= 0:
        return []
    if not values:
        return [fill_value] * target_len
    if len(values) >= target_len:
        return values[:target_len]
    return values + [values[-1]] * (target_len - len(values))


def compute_enterprise_value(
    fcff_series: List[float],
    wacc: float,
    terminal_growth: float,
    discount_convention: str = "year_end",
) -> Dict[str, float]:
    """EV = Σ PV(FCFF) + PV(TV)"""
    pv_fcffs: List[float] = []
    offset = 0.5 if discount_convention == "mid_year" else 0.0
    for t, fcff in enumerate(fcff_series, start=1):
        pv_fcffs.append(fcff * discount_factor(wacc, t - offset))

    last_fcff = fcff_series[-1]
    tv = compute_terminal_value(last_fcff, wacc, terminal_growth)
    # Linked workbooks discount both final FCF and TV at N - 0.5.
    pv_tv = tv * discount_factor(wacc, len(fcff_series) - offset)

    ev = sum(pv_fcffs) + pv_tv
    return {
        "pv_fcffs": pv_fcffs,
        "sum_pv_fcff": sum(pv_fcffs),
        "terminal_value": tv,
        "pv_terminal_value": pv_tv,
        "enterprise_value": ev,
    }


def compute_equity_value(
    enterprise_value: float,
    cash: float,
    investments: float,
    debt: float,
    minority_interest: float,
) -> float:
    """Equity = EV + Cash + Investments - Debt - MinorityInterest"""
    return enterprise_value + cash + investments - debt - minority_interest


def intrinsic_per_share(equity_value: float, diluted_shares: float) -> float:
    """Intrinsic/share = Equity / DilutedShares"""
    if diluted_shares <= 0:
        return float("nan")
    return equity_value / diluted_shares


def _build_fcff_series(inputs: DCFInputs) -> List[float]:
    """根据假设构建逐年的 FCFF 序列。"""
    growth = _pad_series(inputs.revenue_growth, inputs.forecast_years, 0.0)
    if inputs.model_type == "HOLDING":
        profit = inputs.operating_profit_base
        if profit is None:
            raise ValueError("HOLDING requires operating_profit_base")
        if inputs.holding_projection_method == "base_relative":
            # Legacy BRK workbook: B9=base, C9:F9=B9*(1+growth_y1:y4).
            return [profit] + [profit * (1 + g) for g in growth[:-1]]
        series = []
        for g in growth:
            profit *= 1 + g
            series.append(profit)
        return series

    base_margin = (
        inputs.ebit_margin
        if inputs.ebit_margin is not None
        else (inputs.base_ebit / inputs.base_revenue if inputs.base_revenue else 0.0)
    )

    series: List[float] = []
    revenue = inputs.base_revenue
    for i, g in enumerate(growth):
        revenue = revenue * (1.0 + g)
        margin = base_margin
        if inputs.ebit_margin_series and i < len(inputs.ebit_margin_series) and inputs.ebit_margin_series[i] is not None:
            margin = inputs.ebit_margin_series[i]
        ebit = revenue * margin
        if inputs.da_pct_revenue_series and i < len(inputs.da_pct_revenue_series) and inputs.da_pct_revenue_series[i] is not None:
            da = revenue * inputs.da_pct_revenue_series[i]
        elif inputs.da_pct_revenue is not None:
            da = revenue * inputs.da_pct_revenue
        else:
            da = inputs.base_da
        if inputs.capex_pct_revenue_series and i < len(inputs.capex_pct_revenue_series) and inputs.capex_pct_revenue_series[i] is not None:
            capex = revenue * inputs.capex_pct_revenue_series[i]
        elif inputs.capex_pct_revenue is not None:
            capex = revenue * inputs.capex_pct_revenue
        else:
            capex = inputs.base_capex
        if inputs.nwc_pct_revenue_series and i < len(inputs.nwc_pct_revenue_series) and inputs.nwc_pct_revenue_series[i] is not None:
            nwc = revenue * inputs.nwc_pct_revenue_series[i]
        elif inputs.nwc_pct_revenue is not None:
            nwc = revenue * inputs.nwc_pct_revenue
        else:
            nwc = inputs.base_nwc_change
        tax = inputs.tax_rate_series[i] if inputs.tax_rate_series and i < len(inputs.tax_rate_series) and inputs.tax_rate_series[i] is not None else inputs.tax_rate
        series.append(compute_fcff(ebit - inputs.non_operating_expense, tax, da, capex, nwc))
    return series


def _build_revenue_series(inputs: DCFInputs) -> List[float]:
    """按逐年增长率构建收入序列。"""
    growth = _pad_series(inputs.revenue_growth, inputs.forecast_years, 0.0)
    revenue_series: List[float] = []
    revenue = inputs.base_revenue
    for g in growth:
        revenue = revenue * (1.0 + g)
        revenue_series.append(revenue)
    return revenue_series


@dataclass
class DCFOutput:
    """DCF 完整计算结果。"""
    fcff_series: List[float]
    revenue_series: List[float]
    pv_fcffs: List[float]
    sum_pv_fcff: float
    terminal_value: float
    pv_terminal_value: float
    enterprise_value: float
    equity_value: float
    intrinsic_per_share: float
    ev_ebitda: Optional[float] = None
    fcf_yield: Optional[float] = None
    valid: bool = True


def run_dcf(inputs: DCFInputs) -> DCFOutput:
    """执行完整 DCF 计算。"""
    try:
        validate_inputs(inputs)
    except ValueError:
        nan = float("nan")
        return DCFOutput([], [], [], nan, nan, nan, nan, nan, nan, valid=False)
    fcff_series = _build_fcff_series(inputs)
    revenue_series = _build_revenue_series(inputs) if inputs.model_type == "OPERATING" else []

    ev_result = compute_enterprise_value(fcff_series, inputs.wacc, inputs.terminal_growth, inputs.discount_convention)

    equity = compute_equity_value(
        ev_result["enterprise_value"],
        inputs.cash,
        inputs.investments,
        inputs.debt,
        inputs.minority_interest,
    )
    if inputs.model_type == "HOLDING":
        ev_result["enterprise_value"] += inputs.portfolio_value
        equity = ev_result["enterprise_value"] * (1 - inputs.holding_discount)
    ips = intrinsic_per_share(equity, inputs.diluted_shares)

    # 关键指标
    _last_revenue = revenue_series[-1] if revenue_series else inputs.base_revenue
    ev_ebitda = None
    base_ebitda = inputs.base_ebit + inputs.base_da
    if base_ebitda and inputs.model_type == "OPERATING":
        ev_ebitda = ev_result["enterprise_value"] / base_ebitda

    fcf_yield = None
    # FCF Yield = 末期 FCF / 股权价值
    if equity > 0:
        fcf_yield = fcff_series[-1] / equity

    valid = (
        inputs.forecast_years > 0
        and inputs.base_revenue >= 0
        and inputs.base_ebit == inputs.base_ebit
        and inputs.base_da == inputs.base_da
        and inputs.base_capex == inputs.base_capex
        and inputs.base_nwc_change == inputs.base_nwc_change
        and inputs.wacc > 0
        and inputs.terminal_growth < inputs.wacc
        and isfinite(ips)
        and ev_result["enterprise_value"] == ev_result["enterprise_value"]
    )

    return DCFOutput(
        fcff_series=fcff_series,
        revenue_series=revenue_series,
        pv_fcffs=ev_result["pv_fcffs"],
        sum_pv_fcff=ev_result["sum_pv_fcff"],
        terminal_value=ev_result["terminal_value"],
        pv_terminal_value=ev_result["pv_terminal_value"],
        enterprise_value=ev_result["enterprise_value"],
        equity_value=equity,
        intrinsic_per_share=ips,
        ev_ebitda=ev_ebitda,
        fcf_yield=fcf_yield,
        valid=valid,
    )
