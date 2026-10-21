"""P2 估值增强:概率加权 / 多倍数交叉验证 / 三维情景矩阵 / WACC Manual 测试。"""
from __future__ import annotations

import pytest

from app.dcf.engine import DCFInputs
from app.dcf.wacc import WACCInputs, compute_wacc
from app.dcf.cross_check import CrossCheckInputs, run_cross_check
from app.dcf.scenario_matrix import (
    MatrixDim,
    ScenarioMatrixInputs,
    build_scenario_matrix,
)
from app.services import dcf_service
from app.schemas.dcf import DCFCalculateRequest, CrossCheckRequest, ScenarioMatrixRequest, SensitivityRequest


# ---------- WACC Manual 模式 ----------

def _wacc_inputs(mode="auto", manual=None):
    return WACCInputs(
        risk_free_rate=0.04, beta=1.2, equity_risk_premium=0.05,
        pre_tax_cost_of_debt=0.05, tax_rate=0.20,
        market_cap=800.0, debt=200.0, mode=mode, wacc_manual=manual,
    )


def test_wacc_auto_mode():
    res = compute_wacc(_wacc_inputs(mode="auto"))
    assert res["mode"] == "auto"
    assert res["wacc"] == pytest.approx(0.088)
    assert res["wacc_calculated"] == pytest.approx(0.088)
    assert res["is_override"] is False


def test_wacc_manual_mode():
    res = compute_wacc(_wacc_inputs(mode="manual", manual=0.10))
    assert res["mode"] == "manual"
    assert res["wacc"] == pytest.approx(0.10)
    assert res["wacc_calculated"] == pytest.approx(0.088)
    assert res["is_override"] is True


def test_wacc_manual_same_as_calc_not_override():
    res = compute_wacc(_wacc_inputs(mode="manual", manual=0.088))
    assert res["is_override"] is False


# ---------- 概率加权 ----------

def _base_request():
    return DCFCalculateRequest(
        ticker="TEST",
        base_revenue=1000.0, base_ebit=200.0, base_da=50.0, base_capex=70.0, base_nwc_change=30.0,
        forecast_years=5,
        assumptions=[
            {"key": "revenue_cagr", "value": 0.10},
            {"key": "ebit_margin", "value": 0.20},
            {"key": "tax_rate", "value": 0.20},
            {"key": "wacc", "value": 0.09},
            {"key": "terminal_growth", "value": 0.03},
            {"key": "cash", "value": 300.0},
            {"key": "debt", "value": 200.0},
            {"key": "diluted_shares", "value": 100.0},
        ],
        prob_bear=0.20, prob_base=0.60, prob_bull=0.20,
    )


def test_probability_weighting_normalized():
    req = _base_request()
    req.prob_bear = 0.10
    req.prob_base = 0.30
    req.prob_bull = 0.10  # 之和 0.5,应归一化
    out = dcf_service.calculate(req)
    pw = out.probability_weighting
    assert pw is not None
    assert pw.normalized is False
    assert abs(sum(pw.probabilities.values()) - 1.0) < 1e-6
    assert pw.probabilities["bear"] == pytest.approx(0.20)  # 0.10/0.5
    assert pw.probabilities["base"] == pytest.approx(0.60)
    assert pw.probabilities["bull"] == pytest.approx(0.20)


def test_probability_weighting_weighted_value():
    req = _base_request()
    out = dcf_service.calculate(req)
    assert out.probability_weighted_intrinsic is not None
    # 加权 = 0.2*Bear + 0.6*Base + 0.2*Bull,应介于 Bear 与 Bull 之间
    assert out.bear.intrinsic_per_share <= out.probability_weighted_intrinsic <= out.bull.intrinsic_per_share


def test_probability_weighting_zero_reset():
    req = _base_request()
    req.prob_bear = 0.0
    req.prob_base = 0.0
    req.prob_bull = 0.0
    out = dcf_service.calculate(req)
    pw = out.probability_weighting
    assert pw.normalized is True
    assert pw.probabilities["base"] == pytest.approx(0.60)


# ---------- Valuation Cross Check ----------

def test_cross_check_forward_pe():
    inputs = CrossCheckInputs(
        current_price=30.0,
        diluted_shares=100.0,
        forward_eps=2.0,
        pe_multiple=15.0,
        cash=0.0, debt=0.0,
    )
    methods = run_cross_check(inputs)
    pe = next(m for m in methods if m["method"] == "forward_pe")
    assert pe["data_available"] is True
    assert pe["implied_price"] == pytest.approx(30.0)  # 2.0 * 15
    assert pe["upside"] == pytest.approx(0.0)


def test_cross_check_data_availability():
    inputs = CrossCheckInputs(current_price=30.0, diluted_shares=100.0)
    methods = run_cross_check(inputs)
    # 无任何财务输入时,仅 DCF 可能有值(此处 dcf_intrinsic 为空 → 不可用)
    for m in methods:
        if m["method"] == "dcf":
            continue
        assert m["data_available"] is False


def test_cross_check_ev_ebitda():
    inputs = CrossCheckInputs(
        current_price=30.0,
        diluted_shares=100.0,
        base_ebitda=150.0,
        ev_ebitda_multiple=10.0,
        cash=100.0, debt=200.0, minority_interest=0.0,
    )
    methods = run_cross_check(inputs)
    ev = next(m for m in methods if m["method"] == "ev_ebitda")
    assert ev["data_available"] is True
    # EV = 1500, Equity = 1500 + 100 - 200 = 1400, price = 14
    assert ev["implied_price"] == pytest.approx(14.0)


def test_cross_check_service_consensus():
    req = CrossCheckRequest(
        ticker="TEST",
        current_price=30.0,
        diluted_shares=100.0,
        forward_eps=2.0,
        pe_multiple=20.0,
        base_ebitda=150.0,
        ev_ebitda_multiple=10.0,
        forward_revenue=1000.0,
        ev_sales_multiple=3.0,
        cash=100.0, debt=200.0,
    )
    result = dcf_service.cross_check(req)
    assert result.consensus_implied_price is not None
    available = [m.implied_price for m in result.methods if m.data_available]
    assert len(available) >= 3
    assert result.median_implied_price is not None


def test_sensitivity_respects_requested_axes():
    req = SensitivityRequest(
        ticker="TEST",
        x_axis="revenue_growth",
        x_range=[0.05, 0.10],
        y_axis="ebit_margin",
        y_range=[0.15, 0.25],
        assumptions=[
            {"key": "base_revenue", "value": 1000.0},
            {"key": "base_ebit", "value": 200.0},
            {"key": "base_da", "value": 50.0},
            {"key": "base_capex", "value": 70.0},
            {"key": "base_nwc_change", "value": 30.0},
            {"key": "revenue_cagr", "value": 0.10},
            {"key": "ebit_margin", "value": 0.20},
            {"key": "tax_rate", "value": 0.20},
            {"key": "wacc", "value": 0.09},
            {"key": "terminal_growth", "value": 0.03},
            {"key": "cash", "value": 300.0},
            {"key": "debt", "value": 200.0},
            {"key": "diluted_shares", "value": 100.0},
        ],
    )
    result = dcf_service.sensitivity(req)
    assert result.x_axis == "revenue_growth"
    assert result.y_axis == "ebit_margin"
    assert result.grid[0][0] != result.grid[0][1]
    assert result.grid[0][0] != result.grid[1][0]


# ---------- Scenario Matrix ----------

def _base_inputs():
    return DCFInputs(
        base_revenue=1000.0, base_ebit=200.0, base_da=50.0, base_capex=70.0, base_nwc_change=30.0,
        revenue_growth=[0.10] * 5, ebit_margin=0.20, tax_rate=0.20,
        wacc=0.09, terminal_growth=0.03, forecast_years=5,
        cash=300.0, debt=200.0, diluted_shares=100.0,
    )


def test_scenario_matrix_total_combinations():
    matrix = ScenarioMatrixInputs(
        base_inputs=_base_inputs(),
        growth_dim=MatrixDim("Growth", [0.03, 0.08, 0.15]),
        margin_dim=MatrixDim("Margin", [0.12, 0.20, 0.30]),
        wacc_dim=MatrixDim("WACC", [0.08, 0.09, 0.11]),
    )
    result = build_scenario_matrix(matrix)
    assert result["total_combinations"] == 27  # 3×3×3
    assert len(result["combinations"]) == 27
    assert result["stats"]["count"] == 27


def test_scenario_matrix_stats_range():
    matrix = ScenarioMatrixInputs(
        base_inputs=_base_inputs(),
        growth_dim=MatrixDim("Growth", [0.03, 0.15]),
        margin_dim=MatrixDim("Margin", [0.12, 0.30]),
        wacc_dim=MatrixDim("WACC", [0.08, 0.11]),
    )
    result = build_scenario_matrix(matrix)
    assert result["stats"]["min"] < result["stats"]["max"]


def test_scenario_matrix_probability_weighted():
    matrix = ScenarioMatrixInputs(
        base_inputs=_base_inputs(),
        growth_dim=MatrixDim("Growth", [0.03, 0.08, 0.15], [0.3, 0.5, 0.2]),
        margin_dim=MatrixDim("Margin", [0.12, 0.20, 0.30], [0.3, 0.5, 0.2]),
        wacc_dim=MatrixDim("WACC", [0.08, 0.09, 0.11], [0.3, 0.5, 0.2]),
    )
    result = build_scenario_matrix(matrix)
    assert result["probability_weighted_intrinsic"] is not None
    pw = result["probability_weighted_intrinsic"]["value"]
    assert pw > 0


def test_scenario_matrix_service():
    req = ScenarioMatrixRequest(
        ticker="TEST",
        assumptions=[
            {"key": "base_revenue", "value": 1000.0},
            {"key": "base_ebit", "value": 200.0},
            {"key": "base_da", "value": 50.0},
            {"key": "base_capex", "value": 70.0},
            {"key": "base_nwc_change", "value": 30.0},
            {"key": "ebit_margin", "value": 0.20},
            {"key": "tax_rate", "value": 0.20},
            {"key": "wacc", "value": 0.09},
            {"key": "terminal_growth", "value": 0.03},
            {"key": "cash", "value": 300.0},
            {"key": "debt", "value": 200.0},
            {"key": "diluted_shares", "value": 100.0},
        ],
        forecast_years=5,
    )
    result = dcf_service.scenario_matrix(req)
    assert result.total_combinations == 27
    assert result.stats is not None
