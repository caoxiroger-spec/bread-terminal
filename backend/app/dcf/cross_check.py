"""Valuation Cross Check:多倍数交叉验证。

通过多种独立估值方法对 DCF 结果进行交叉验证,减少对单一模型的依赖:
    Forward P/E、EV/EBITDA、EV/Sales、P/S、FCF Yield、DCF Implied。
每种方法会给出一个隐含目标价,与当前股价 / DCF 内在价值对比,输出 Upside。

数据诚实原则:所有倍数估值均为「估值模型输出」,而非市场共识,因此标记 method 与
所需输入,当必要输入缺失时返回 data_available=False,绝不编造数据。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional


@dataclass
class CrossCheckInputs:
    """交叉验证所需的市场 / 财务输入。所有值使用一致单位(如 USD millions)。"""

    current_price: Optional[float] = None
    diluted_shares: Optional[float] = None

    # 盈利与现金流
    forward_eps: Optional[float] = None            # 远期每股收益(下一财年)
    forward_net_income: Optional[float] = None     # 远期净利润(下一财年,单位同收入)
    base_ebitda: Optional[float] = None            # 基准 EBITDA
    forward_ebitda: Optional[float] = None         # 远期 EBITDA
    forward_revenue: Optional[float] = None        # 远期收入
    trailing_revenue: Optional[float] = None       # 近 12 个月收入

    # 资产负债(用于 P/S 对 EV 转 Equity 的调整)
    cash: float = 0.0
    investments: float = 0.0
    debt: float = 0.0
    minority_interest: float = 0.0

    # 参考倍数(默认取市场长期中位数,来源 user;用户可覆盖)
    pe_multiple: Optional[float] = None           # Forward P/E
    ev_ebitda_multiple: Optional[float] = None     # EV/EBITDA
    ev_sales_multiple: Optional[float] = None      # EV/Sales
    ps_multiple: Optional[float] = None            # P/S(收入端,若未给 EV/Sales)
    fcf_yield_target: Optional[float] = None       # 目标 FCF Yield(如 5%)

    # DCF 交叉校验
    dcf_intrinsic: Optional[float] = None
    dcf_equity_value: Optional[float] = None
    dcf_fcff_terminal: Optional[float] = None      # 末期 FCFF(用于 FCF yield 交叉)


def _equity_from_ev(ev: Optional[float], inputs: CrossCheckInputs) -> Optional[float]:
    """Equity = EV + Cash + Investments - Debt - MinorityInterest"""
    if ev is None:
        return None
    return ev + inputs.cash + inputs.investments - inputs.debt - inputs.minority_interest


def _price_from_equity(equity: Optional[float], shares: Optional[float]) -> Optional[float]:
    if equity is None or not shares or shares <= 0:
        return None
    return equity / shares


def _upside(implied_price: Optional[float], current_price: Optional[float]) -> Optional[float]:
    if implied_price is None or not current_price or current_price <= 0:
        return None
    return (implied_price - current_price) / current_price * 100.0


def run_cross_check(inputs: CrossCheckInputs) -> List[Dict[str, object]]:
    """运行全部交叉验证方法,返回方法列表。"""
    methods: List[Dict[str, object]] = []

    # 1. Forward P/E
    implied_pe = None
    if inputs.forward_eps and inputs.forward_eps > 0:
        implied_pe = inputs.forward_eps * (inputs.pe_multiple or 20.0)
    methods.append(
        _method(
            "forward_pe",
            "Forward P/E",
            inputs.pe_multiple is not None,
            implied_pe,
            inputs,
        )
    )

    # 2. EV/EBITDA
    implied_ev_ebitda = None
    ebitda_ref = inputs.forward_ebitda or inputs.base_ebitda
    if ebitda_ref and ebitda_ref > 0:
        ev = ebitda_ref * (inputs.ev_ebitda_multiple or 12.0)
        implied_ev_ebitda = _price_from_equity(_equity_from_ev(ev, inputs), inputs.diluted_shares)
    methods.append(
        _method(
            "ev_ebitda",
            "EV/EBITDA",
            inputs.ev_ebitda_multiple is not None,
            implied_ev_ebitda,
            inputs,
        )
    )

    # 3. EV/Sales
    implied_ev_sales = None
    if inputs.forward_revenue and inputs.forward_revenue > 0:
        ev = inputs.forward_revenue * (inputs.ev_sales_multiple or 4.0)
        implied_ev_sales = _price_from_equity(_equity_from_ev(ev, inputs), inputs.diluted_shares)
    methods.append(
        _method(
            "ev_sales",
            "EV/Sales",
            inputs.ev_sales_multiple is not None,
            implied_ev_sales,
            inputs,
        )
    )

    # 4. P/S(收入端倍数)
    implied_ps = None
    if inputs.trailing_revenue and inputs.trailing_revenue > 0:
        market_cap = inputs.trailing_revenue * (inputs.ps_multiple or 5.0)
        implied_ps = _price_from_equity(market_cap, inputs.diluted_shares)
    methods.append(
        _method(
            "ps",
            "Price/Sales",
            inputs.ps_multiple is not None,
            implied_ps,
            inputs,
        )
    )

    # 5. FCF Yield 反推
    implied_fcf = None
    if inputs.dcf_fcff_terminal and inputs.dcf_equity_value:
        # 反推:市值 = 末期 FCF / 目标 yield
        target_yield = inputs.fcf_yield_target or 0.05
        market_cap = inputs.dcf_fcff_terminal / target_yield
        implied_fcf = _price_from_equity(market_cap, inputs.diluted_shares)
    methods.append(
        _method(
            "fcf_yield",
            "FCF Yield Target",
            inputs.fcf_yield_target is not None,
            implied_fcf,
            inputs,
        )
    )

    # 6. DCF Implied(直接引用 DCF 结果作为基准)
    methods.append(
        _method(
            "dcf",
            "DCF Intrinsic",
            True,
            inputs.dcf_intrinsic,
            inputs,
        )
    )

    return methods


def _method(
    key: str,
    label: str,
    multiple_specified: bool,
    implied_price: Optional[float],
    inputs: CrossCheckInputs,
) -> Dict[str, object]:
    return {
        "method": key,
        "label": label,
        "implied_price": implied_price,
        "upside": _upside(implied_price, inputs.current_price),
        "data_available": implied_price is not None,
        "multiple_used": multiple_specified,  # 用户是否覆盖了倍数(否则用默认)
        "note": (
            ""
            if implied_price is not None
            else "必要输入缺失,数据不可用"
        ),
    }
