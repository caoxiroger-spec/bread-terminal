"""WACC / 敏感性 / 三情景 单元测试。"""
from __future__ import annotations

import pytest

from app.dcf.engine import DCFInputs
from app.dcf.scenarios import build_scenarios
from app.dcf.sensitivity import build_sensitivity_grid
from app.dcf.wacc import WACCInputs, compute_wacc, cost_of_equity, wacc_override_detected


def test_cost_of_equity():
    # Ke = 4% + 1.2 × 5% = 10%
    assert cost_of_equity(0.04, 1.2, 0.05) == pytest.approx(0.10)


def test_compute_wacc():
    inputs = WACCInputs(
        risk_free_rate=0.04, beta=1.2, equity_risk_premium=0.05,
        pre_tax_cost_of_debt=0.05, tax_rate=0.20,
        market_cap=800.0, debt=200.0,
    )
    # Ke=0.10, Kd*(1-T)=0.05*0.8=0.04
    # WACC = 0.8*0.10 + 0.2*0.04 = 0.088
    res = compute_wacc(inputs)
    assert res["cost_of_equity"] == pytest.approx(0.10)
    assert res["cost_of_debt_after_tax"] == pytest.approx(0.04)
    assert res["weight_equity"] == pytest.approx(0.8)
    assert res["weight_debt"] == pytest.approx(0.2)
    assert res["wacc"] == pytest.approx(0.088)


def test_wacc_no_debt():
    inputs = WACCInputs(
        risk_free_rate=0.04, beta=1.2, equity_risk_premium=0.05,
        pre_tax_cost_of_debt=0.05, tax_rate=0.20,
        market_cap=800.0, debt=0.0,
    )
    res = compute_wacc(inputs)
    assert res["wacc"] == pytest.approx(0.10)
    assert res["weight_debt"] == pytest.approx(0.0)


def test_wacc_override_detected():
    assert wacc_override_detected(0.10, 0.088) is True
    assert wacc_override_detected(0.088, 0.088) is False


def test_sensitivity_grid_shape():
    inputs = DCFInputs(
        base_revenue=1000.0, base_ebit=200.0, base_da=50.0, base_capex=70.0, base_nwc_change=30.0,
        revenue_growth=[0.10] * 5, ebit_margin=0.20, tax_rate=0.20,
        wacc=0.09, terminal_growth=0.03, forecast_years=5,
        cash=300.0, debt=200.0, diluted_shares=100.0,
    )
    wacc_range = [0.07, 0.08, 0.09, 0.10]
    g_range = [0.01, 0.02, 0.03]
    grid = build_sensitivity_grid(inputs, wacc_range, g_range)
    assert grid["x_values"] == wacc_range
    assert grid["y_values"] == g_range
    assert len(grid["grid"]) == 3  # g 行数
    assert len(grid["grid"][0]) == 4  # wacc 列数


def test_sensitivity_grid_monotonic():
    """WACC 越高,内在价值越低;g 越高,内在价值越高。"""
    inputs = DCFInputs(
        base_revenue=1000.0, base_ebit=200.0, base_da=50.0, base_capex=70.0, base_nwc_change=30.0,
        revenue_growth=[0.10] * 5, ebit_margin=0.20, tax_rate=0.20,
        wacc=0.09, terminal_growth=0.03, forecast_years=5,
        cash=300.0, debt=200.0, diluted_shares=100.0,
    )
    grid = build_sensitivity_grid(inputs, [0.08, 0.09, 0.10], [0.02, 0.03])
    # 同一行(g 固定),wacc 增加 → 价值降低
    assert grid["grid"][0][0] > grid["grid"][0][1] > grid["grid"][0][2]
    # 同一列(wacc 固定),g 增加 → 价值增加
    assert grid["grid"][0][0] < grid["grid"][1][0]


def test_scenarios_order():
    """Bear < Base < Bull 的内在价值排序。"""
    inputs = DCFInputs(
        base_revenue=1000.0, base_ebit=200.0, base_da=50.0, base_capex=70.0, base_nwc_change=30.0,
        revenue_growth=[0.10] * 5, ebit_margin=0.20, tax_rate=0.20,
        wacc=0.09, terminal_growth=0.03, forecast_years=5,
        cash=300.0, debt=200.0, diluted_shares=100.0,
    )
    scenarios = build_scenarios(inputs)
    bear_v = scenarios["bear"].intrinsic_per_share
    base_v = scenarios["base"].intrinsic_per_share
    bull_v = scenarios["bull"].intrinsic_per_share
    assert bear_v < base_v < bull_v
