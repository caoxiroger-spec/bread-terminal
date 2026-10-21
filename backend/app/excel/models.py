"""Excel 导出数据模型。

ExcelModel 聚合导出一张工作簿所需的所有数据:
公司信息、市场数据、历史财务、DCF 输入与结果、WACC 明细、
敏感性网格、三情景、估值交叉验证、股票新闻。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class ExcelModel:
    ticker: str
    scenario: str = "base"
    currency: str = "USD"
    unit: str = "millions"
    generated_at: Optional[str] = None

    # ---- 公司信息 (Cover / Market Data / Sources) ----
    company: Dict[str, Any] = field(default_factory=dict)
    market: Dict[str, Any] = field(default_factory=dict)

    # ---- 历史财务 (Historical Financials) ----
    # financials: {period: {fiscal_year, data:{revenue,ebit,da,capex,nwc_change,...}}}
    financials: List[Dict[str, Any]] = field(default_factory=list)

    # ---- DCF 输入假设 (Assumptions) ----
    assumptions: Dict[str, Any] = field(default_factory=dict)
    assumption_sources: Dict[str, str] = field(default_factory=dict)
    dcf_request: Dict[str, Any] = field(default_factory=dict)

    # ---- DCF 计算结果 (Forecast / DCF / Bull/Base/Bear / Sensitivity) ----
    dcf_result: Dict[str, Any] = field(default_factory=dict)          # base 情景 DCFResultOut
    scenario_series: Dict[str, Dict[str, Any]] = field(default_factory=dict)  # {base,bull,bear} fcff/revenue
    sensitivity: Dict[str, Any] = field(default_factory=dict)
    cross_check: Dict[str, Any] = field(default_factory=dict)

    # ---- Stock News ----
    stock_news: Dict[str, Any] = field(default_factory=dict)

    # ---- 资料来源 (Sources) ----
    sources: List[Dict[str, Any]] = field(default_factory=list)

    # ---- 审计报告 ----
    audit: Dict[str, Any] = field(default_factory=dict)

    def is_demo(self) -> bool:
        return bool((self.company or {}).get("is_mock") or (self.market or {}).get("is_mock"))


def safe_num(v, default: float = 0.0) -> float:
    """安全转 float,NaN/None 转 default。"""
    if v is None:
        return default
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    if f != f:  # NaN
        return default
    return f
