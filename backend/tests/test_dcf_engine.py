"""DCF 引擎单元测试。

包含用户指定的固定测试案例:
    Revenue=1000, Growth=10%, EBIT Margin=20%, Tax=20%,
    D&A=50, Capex=70, ΔNWC=30, WACC=9%, g=3%,
    Debt=200, Cash=300, Shares=100

预期(独立手算):
    Y1 FCFF = 126.0
    Y2 FCFF = 143.6
    Y3 FCFF = 162.96
    Y4 FCFF = 184.256
    Y5 FCFF = 207.6816
    PV FCFF 合计 ≈ 627.8
    TV        ≈ 3565.2
    EV        ≈ 2944.8
    Equity    ≈ 3044.8
    Intrinsic ≈ 30.45
"""
from __future__ import annotations

import pytest

from app.dcf.engine import (
    DCFInputs,
    compute_enterprise_value,
    compute_equity_value,
    compute_fcff,
    compute_nopat,
    compute_terminal_value,
    discount_factor,
    intrinsic_per_share,
    run_dcf,
)


def _base_inputs() -> DCFInputs:
    return DCFInputs(
        base_revenue=1000.0,
        base_ebit=200.0,
        base_da=50.0,
        base_capex=70.0,
        base_nwc_change=30.0,
        revenue_growth=[0.10] * 5,
        ebit_margin=0.20,
        tax_rate=0.20,
        wacc=0.09,
        terminal_growth=0.03,
        forecast_years=5,
        cash=300.0,
        debt=200.0,
        diluted_shares=100.0,
    )


def test_nopat():
    assert compute_nopat(200.0, 0.20) == pytest.approx(160.0)


def test_fcff_base_year():
    # EBIT=200, NOPAT=160, FCFF=160+50-70-30=110
    assert compute_fcff(200.0, 0.20, 50.0, 70.0, 30.0) == pytest.approx(110.0)


def test_discount_factor():
    assert discount_factor(0.09, 1) == pytest.approx(1 / 1.09)
    assert discount_factor(0.09, 2) == pytest.approx(1 / (1.09 ** 2))


def test_terminal_value():
    # FCF_n=207.6816, FCF_{n+1}=207.6816*1.03, TV=FCF_{n+1}/(0.09-0.03)
    fcf_next = 207.6816 * 1.03
    assert compute_terminal_value(207.6816, 0.09, 0.03) == pytest.approx(fcf_next / 0.06)


def test_terminal_value_undefined_when_g_ge_wacc():
    assert compute_terminal_value(100.0, 0.03, 0.03) != compute_terminal_value(100.0, 0.03, 0.03)  # NaN


def test_fcff_series():
    out = run_dcf(_base_inputs())
    expected = [126.0, 143.6, 162.96, 184.256, 207.6816]
    for got, exp in zip(out.fcff_series, expected):
        assert got == pytest.approx(exp, rel=1e-6)


def test_full_dcf_fixed_case():
    """固定测试案例:验证 EV / Equity / Intrinsic 与独立计算一致。"""
    out = run_dcf(_base_inputs())

    # PV FCFF 合计
    assert out.sum_pv_fcff == pytest.approx(627.8, rel=2e-2)

    # Terminal Value
    assert out.terminal_value == pytest.approx(3565.2, rel=2e-2)

    # Enterprise Value
    assert out.enterprise_value == pytest.approx(2944.8, rel=2e-2)

    # Equity = EV + Cash - Debt
    assert out.equity_value == pytest.approx(2944.8 + 300 - 200, rel=2e-2)

    # Intrinsic / share
    assert out.intrinsic_per_share == pytest.approx(30.45, rel=2e-2)

    # 一致性: equity = ev + cash + investments - debt - minority
    assert out.equity_value == pytest.approx(
        out.enterprise_value + 300.0 + 0.0 - 200.0 - 0.0, rel=1e-9
    )


def test_equity_value():
    assert compute_equity_value(2944.8, 300.0, 50.0, 200.0, 10.0) == pytest.approx(3084.8)


def test_intrinsic_per_share():
    assert intrinsic_per_share(3044.8, 100.0) == pytest.approx(30.448)


def test_intrinsic_zero_shares_nan():
    assert intrinsic_per_share(100.0, 0.0) != intrinsic_per_share(100.0, 0.0)


def test_wacc_gt_terminal_growth_required():
    # 当 wacc <= g 时结果 invalid
    bad = _base_inputs()
    bad.terminal_growth = 0.15
    out = run_dcf(bad)
    assert out.valid is False
