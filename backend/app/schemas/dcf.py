"""DCF 相关的 Pydantic schema。"""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class DCFAssumptionIn(BaseModel):
    """单个假设输入。"""
    key: str
    value: Optional[float] = None
    source: str = "user"  # user / auto / manual / ai
    is_override: bool = False
    note: Optional[str] = None


class ScenarioParams(BaseModel):
    """三情景参数覆盖。"""
    revenue_growth: Optional[Dict[str, float]] = None  # 逐年 growth
    ebit_margin: Optional[float] = None
    tax_rate: Optional[float] = None
    wacc: Optional[float] = None
    terminal_growth: Optional[float] = None
    probability: Optional[float] = None  # 0-1,用于概率加权
    operating_profit_base: Optional[float] = None
    portfolio_value: Optional[float] = None
    holding_discount: Optional[float] = None


class DCFCalculateRequest(BaseModel):
    company_id: Optional[str] = None
    ticker: Optional[str] = None
    currency: Optional[str] = "USD"
    unit: Optional[str] = "millions"

    # 基础数据(若 ticker/company 无法获取历史,可手工提供基准年)
    base_revenue: Optional[float] = None
    base_ebit: Optional[float] = None
    base_da: Optional[float] = None
    base_capex: Optional[float] = None
    base_nwc_change: Optional[float] = None

    # 假设
    forecast_years: int = 5
    model_type: Literal["OPERATING", "HOLDING"] = "OPERATING"
    discount_convention: Literal["mid_year", "year_end"] = "mid_year"
    holding_projection_method: Literal["compound", "base_relative"] = "compound"
    assumptions: List[DCFAssumptionIn] = Field(default_factory=list)
    scenarios: Optional[Dict[str, ScenarioParams]] = None  # base/bull/bear

    # 情景概率(Bear/Base/Bull)
    prob_bear: Optional[float] = 0.20
    prob_base: Optional[float] = 0.60
    prob_bull: Optional[float] = 0.20


class DCFBridgeStep(BaseModel):
    label: str
    value: float
    unit: Optional[str] = None


class ProbabilityWeighting(BaseModel):
    """概率加权明细。"""
    probabilities: Dict[str, float] = {}   # bear/base/bull
    normalized: bool = False
    sum: float = 1.0
    weighted_intrinsic: Optional[float] = None
    note: Optional[str] = None


class DCFResultOut(BaseModel):
    ticker: Optional[str] = None
    currency: Optional[str] = "USD"
    unit: Optional[str] = "millions"
    forecast_years: int = 5
    model_type: str = "OPERATING"
    discount_convention: str = "mid_year"
    holding_projection_method: str = "compound"
    scenario_errors: Dict[str, str] = Field(default_factory=dict)
    price_comparison: Optional[Dict[str, Any]] = None

    # 情景结果
    base: Optional["ScenarioResult"] = None
    bull: Optional["ScenarioResult"] = None
    bear: Optional["ScenarioResult"] = None

    # 概率加权
    probability_weighted_intrinsic: Optional[float] = None
    probability_weighting: Optional[ProbabilityWeighting] = None

    # DCF 桥接图
    bridge: Optional[List[DCFBridgeStep]] = None

    # WACC
    wacc_detail: Optional[Dict[str, Any]] = None

    # 关键指标
    metrics: Optional[Dict[str, Any]] = None

    # 敏感性
    sensitivity: Optional[Dict[str, Any]] = None

    # 校验
    checks: Optional[Dict[str, Any]] = None


class ScenarioResult(BaseModel):
    scenario: str
    ev: float
    equity_value: float
    intrinsic_per_share: float
    terminal_value: float
    upside: Optional[float] = None  # %, only for a same-currency price
    fcff_series: Optional[Dict[str, float]] = None
    terminal_growth: float
    wacc: float


class SensitivityRequest(BaseModel):
    ticker: Optional[str] = None
    company_id: Optional[str] = None
    currency: str = "USD"
    forecast_years: Optional[int] = None
    model_type: Literal["OPERATING", "HOLDING"] = "OPERATING"
    discount_convention: Literal["mid_year", "year_end"] = "mid_year"
    holding_projection_method: Literal["compound", "base_relative"] = "compound"
    x_axis: str = "wacc"  # wacc / terminal_growth
    x_range: List[float] = Field(default_factory=lambda: [0.07, 0.075, 0.08, 0.085, 0.09, 0.095, 0.10])
    y_axis: str = "terminal_growth"
    y_range: List[float] = Field(default_factory=lambda: [0.01, 0.015, 0.02, 0.025, 0.03, 0.035])
    assumptions: List[DCFAssumptionIn] = Field(default_factory=list)


class SensitivityResult(BaseModel):
    currency: str = "USD"
    forecast_years: int = 5
    model_type: str = "OPERATING"
    discount_convention: str = "mid_year"
    x_axis: str
    y_axis: str
    x_values: List[float]
    y_values: List[float]
    grid: List[List[float]]  # grid[y][x] = intrinsic/share
    base_intrinsic: Optional[float] = None


# ============ P2: Valuation Cross Check ============

class CrossCheckRequest(BaseModel):
    currency: Literal["USD", "CNY", "HKD", "EUR"] = "USD"
    ticker: Optional[str] = None
    company_id: Optional[str] = None
    current_price: Optional[float] = None
    diluted_shares: Optional[float] = None

    forward_eps: Optional[float] = None
    forward_net_income: Optional[float] = None
    base_ebitda: Optional[float] = None
    forward_ebitda: Optional[float] = None
    forward_revenue: Optional[float] = None
    trailing_revenue: Optional[float] = None

    cash: Optional[float] = 0.0
    investments: Optional[float] = 0.0
    debt: Optional[float] = 0.0
    minority_interest: Optional[float] = 0.0

    # 用户可覆盖的参考倍数(否则用默认)
    pe_multiple: Optional[float] = None
    ev_ebitda_multiple: Optional[float] = None
    ev_sales_multiple: Optional[float] = None
    ps_multiple: Optional[float] = None
    fcf_yield_target: Optional[float] = None

    # DCF 结果(可选,用于 DCF Implied 与 FCF Yield 交叉)
    dcf_intrinsic: Optional[float] = None
    dcf_equity_value: Optional[float] = None
    dcf_fcff_terminal: Optional[float] = None


class CrossCheckMethod(BaseModel):
    method: str
    label: str
    implied_price: Optional[float] = None
    upside: Optional[float] = None          # %
    data_available: bool = False
    multiple_used: bool = False
    note: Optional[str] = None


class CrossCheckResult(BaseModel):
    ticker: Optional[str] = None
    currency: Optional[str] = "USD"
    current_price: Optional[float] = None
    methods: List[CrossCheckMethod] = []
    median_implied_price: Optional[float] = None
    consensus_implied_price: Optional[float] = None   # 可用方法的平均值


# ============ P2: Scenario Matrix ============

class MatrixDimIn(BaseModel):
    label: str
    values: List[float]
    probabilities: Optional[List[float]] = None


class ScenarioMatrixRequest(DCFCalculateRequest):
    """三维情景矩阵请求:继承 DCFCalculateRequest 以复用基础数据与假设。"""
    revenue_growth_values: Optional[List[float]] = None
    ebit_margin_values: Optional[List[float]] = None
    wacc_values: Optional[List[float]] = None
    growth_probabilities: Optional[List[float]] = None
    margin_probabilities: Optional[List[float]] = None
    wacc_probabilities: Optional[List[float]] = None


class MatrixCombination(BaseModel):
    revenue_growth: float
    ebit_margin: float
    wacc: float
    intrinsic_per_share: Optional[float] = None
    equity_value: Optional[float] = None
    ev: Optional[float] = None
    fcff_terminal: Optional[float] = None
    valid: bool = True


class MatrixStats(BaseModel):
    min: Optional[float] = None
    max: Optional[float] = None
    mean: Optional[float] = None
    median: Optional[float] = None
    p5: Optional[float] = None
    p25: Optional[float] = None
    p75: Optional[float] = None
    p95: Optional[float] = None
    count: int = 0


class ScenarioMatrixResult(BaseModel):
    ticker: Optional[str] = None
    dimensions: Dict[str, List[float]] = {}
    total_combinations: int = 0
    combinations: List[MatrixCombination] = []
    stats: Optional[MatrixStats] = None
    probability_weighted_intrinsic: Optional[Dict[str, Any]] = None
