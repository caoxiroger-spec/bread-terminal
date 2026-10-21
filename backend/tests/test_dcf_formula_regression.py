"""Independent formula oracles, not equality checks between shared-engine callers.

Expected values use Decimal arithmetic and literal inputs or raw workbook cells.
No production projection, discount, valuation, or input-adapter helper is used
to compute an expected result. These tests do not run Excel recalculation.
"""
from contextlib import closing
from decimal import Decimal, localcontext

import pytest
from openpyxl import load_workbook

from app.schemas.dcf import DCFCalculateRequest
from app.services.dcf_service import calculate
from app.services.excel_model_service import load_model, model_to_request


def D(value):
    return Decimal(str(value))


def reference_pv(fcfs, wacc, growth, convention="mid_year"):
    offset = D("0.5") if convention == "mid_year" else D(0)
    explicit = sum(f / (1 + wacc) ** (D(i + 1) - offset) for i, f in enumerate(fcfs))
    terminal = fcfs[-1] * (1 + growth) / (wacc - growth)
    pv_terminal = terminal / (1 + wacc) ** (D(len(fcfs)) - offset)
    return explicit, terminal, pv_terminal


def assert_components(actual, fcfs, explicit, terminal, pv_terminal, enterprise, equity, shares):
    bridge = {step.label: step.value for step in actual.bridge}
    assert list(actual.base.fcff_series.values()) == pytest.approx([float(f) for f in fcfs], rel=1e-12)
    assert bridge["PV of Explicit FCF"] == pytest.approx(float(explicit), rel=1e-12)
    assert actual.base.terminal_value == pytest.approx(float(terminal), rel=1e-12)
    assert bridge["PV of Terminal Value"] == pytest.approx(float(pv_terminal), rel=1e-12)
    assert actual.base.ev == pytest.approx(float(enterprise), rel=1e-12)
    assert actual.base.equity_value == pytest.approx(float(equity), rel=1e-12)
    assert actual.base.intrinsic_per_share == pytest.approx(float(equity / shares), rel=1e-12)


@pytest.mark.parametrize("years", [5, 10])
@pytest.mark.parametrize("convention", ["mid_year", "year_end"])
def test_literal_operating_formula_and_discount_periods(years, convention):
    assumptions = {"revenue_cagr": 0.10, "ebit_margin": 0.20, "tax_rate": 0.20,
                   "wacc": 0.09, "terminal_growth": 0.03,
                   "cash": 300, "debt": 200, "diluted_shares": 100}
    request = DCFCalculateRequest(
        base_revenue=1000, base_ebit=200, base_da=50, base_capex=70,
        base_nwc_change=30, forecast_years=years, discount_convention=convention,
        assumptions=[{"key": k, "value": v} for k, v in assumptions.items()],
    )
    with localcontext() as context:
        context.prec = 40
        # Direct NOPAT + D&A - CapEx - delta-NWC, independent of returned FCF.
        fcfs = [D(1000) * D("1.10") ** t * D("0.20") * D("0.80") + D(50) - D(70) - D(30)
                for t in range(1, years + 1)]
        explicit, terminal, pv_terminal = reference_pv(fcfs, D("0.09"), D("0.03"), convention)
        enterprise = explicit + pv_terminal
        equity = enterprise + D(300) - D(200)
        assert_components(calculate(request), fcfs, explicit, terminal, pv_terminal,
                          enterprise, equity, D(100))


@pytest.mark.parametrize("ticker", ["NVDA", "PDD", "BRK.B"])
def test_raw_workbook_formulas_against_independent_expected(workbook_models, ticker):
    with closing(load_workbook(workbook_models[ticker], data_only=False, read_only=True)) as workbook, \
            localcontext() as context:
        context.prec = 40
        a, income, dcf = workbook.worksheets[1], workbook.worksheets[2], workbook.worksheets[5]
        value = lambda cell: D(a[cell].value)
        assert a["B31"].value == "=B28*(1-B30)+B29*(1-B18)*B30"
        assert a["B28"].value == "=B25+B27*B26"
        wacc = (value("B25") + value("B27") * value("B26")) * (1 - value("B30"))
        wacc += value("B29") * (1 - value("B18")) * value("B30")
        growth = value("B34")
        unit = D("1e8")
        if ticker == "BRK.B":
            assert dcf["B9"].value == f"={a.title}!B43"
            # Trace the actual B9:F9 references, including repeated B9 and the unused B9 assumption.
            fcfs = [value("B43") * unit]
            for col, row in zip("CDEF", range(5, 9)):
                assert dcf[f"{col}9"].value == f"=B9*(1+{a.title}!B{row})"
                fcfs.append(value("B43") * (1 + value(f"B{row}")) * unit)
        else:
            assert a["B15"].value == "=B12-B13-B14"
            margin = value("B12") - value("B13") - value("B14")
            revenue, fcfs = D(income["F4"].value) * unit, []
            for row in range(5, 10):
                revenue *= 1 + value(f"B{row}")
                fcfs.append(revenue * (margin * (1 - value("B18")) + value("B19") - value("B20") - value("B21")))
        explicit, terminal, pv_terminal = reference_pv(fcfs, wacc, growth)
        enterprise = explicit + pv_terminal
        if ticker == "BRK.B":
            enterprise += value("B42") * unit
            equity = enterprise * (1 - value("B44"))
        else:
            equity = enterprise - value("B39") * unit
        shares = value("B38") * unit

    # Only the actual side invokes production parsing and calculation.
    parsed = load_model(ticker)
    actual = calculate(DCFCalculateRequest(**model_to_request(parsed)))
    assert parsed["assumptions"]["wacc"] == pytest.approx(float(wacc), rel=1e-12)
    assert_components(actual, fcfs, explicit, terminal, pv_terminal, enterprise, equity, shares)


@pytest.mark.parametrize("last_growth", [0.03, 0.99])
def test_brk_real_input_snapshot_matches_b9_f9_not_monitor_compounding(last_growth):
    assumptions = {
        "operating_profit_base": 319.73 * 1e8, "portfolio_value": 7090 * 1e8,
        "holding_discount": 0.10, "diluted_shares": 21.5734 * 1e8,
        "wacc": 0.0811411, "terminal_growth": 0.025,
        "revenue_growth_y1": 0.05, "revenue_growth_y2": 0.05,
        "revenue_growth_y3": 0.04, "revenue_growth_y4": 0.03, "revenue_growth_y5": last_growth,
    }
    request = DCFCalculateRequest(
        ticker="BRK.B", model_type="HOLDING", holding_projection_method="base_relative",
        forecast_years=5, discount_convention="mid_year", currency="USD", unit="raw",
        assumptions=[{"key": k, "value": v} for k, v in assumptions.items()],
    )
    with localcontext() as context:
        context.prec = 40
        # Literal evaluations of the inspected source workbook's B9:F9, in hundreds of millions.
        fcfs = [D(f) * D("1e8") for f in ("319.73", "335.7165", "335.7165", "332.5192", "329.3219")]
        explicit, terminal, pv_terminal = reference_pv(fcfs, D("0.0811411"), D("0.025"))
        enterprise = explicit + pv_terminal + D("7090e8")
        equity = enterprise * D("0.90")
        shares = D("21.5734e8")
        assert float(equity / shares) == pytest.approx(529.3897848270088, rel=1e-12)
        assert_components(calculate(request), fcfs, explicit, terminal, pv_terminal,
                          enterprise, equity, shares)
