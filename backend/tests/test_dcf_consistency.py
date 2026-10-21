from copy import deepcopy
from dataclasses import replace
from math import sqrt

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.api import dcf as api
from app.dcf.engine import run_dcf
from app.schemas.dcf import DCFCalculateRequest, SensitivityRequest
from app.services import dcf_service as service
from app.services import excel_model_service as excel
from app.services.dcf_defaults import build_default_assumptions


def request(**changes):
    data = dict(
        ticker="TEST", base_revenue=1000, base_ebit=200, base_da=50,
        base_capex=70, base_nwc_change=30, forecast_years=5,
        assumptions=[{"key": k, "value": v} for k, v in {
            "revenue_cagr": 0.10, "ebit_margin": 0.20, "tax_rate": 0.20,
            "wacc": 0.09, "terminal_growth": 0.03, "cash": 300,
            "debt": 200, "diluted_shares": 100,
        }.items()],
    )
    data.update(changes)
    return DCFCalculateRequest(**data)


def sensitivity_request(req, **changes):
    data = req.model_dump()
    data["assumptions"] += [{"key": k, "value": data[k]} for k in
                            ("base_revenue", "base_ebit", "base_da", "base_capex", "base_nwc_change")]
    data.update(x_range=[0.09], y_range=[0.03])
    data.update(changes)
    return SensitivityRequest(**data)


def override(req, key, value, explicit=True):
    data = req.model_dump()
    data["assumptions"].append({"key": key, "value": value, "is_override": explicit})
    return DCFCalculateRequest(**data)


@pytest.fixture
def client(monkeypatch):
    app = FastAPI()
    app.include_router(api.router)
    monkeypatch.setattr(api.company_service, "get_market", lambda _: {"price": 80, "currency": "USD"})
    return TestClient(app)


@pytest.mark.parametrize("ticker", ["NVDA", "BRK.B", "PDD"])
def test_workbook_defaults_calculate_and_sensitivity_agree(workbook_models, ticker):
    m = excel.load_model(ticker)
    d = build_default_assumptions(ticker)
    req = DCFCalculateRequest(**d["dcf_request"])
    out = service.calculate(req)
    sens = service.sensitivity(sensitivity_request(req, x_range=[out.base.wacc], y_range=[out.base.terminal_growth]))
    assert d["forecast_years"] == out.forecast_years == sens.forecast_years == 5
    assert d["base_intrinsic"] == pytest.approx(out.base.intrinsic_per_share, rel=1e-12)
    assert sens.grid[0][0] == pytest.approx(out.base.intrinsic_per_share, rel=1e-12)
    assert sens.base_intrinsic == pytest.approx(out.base.intrinsic_per_share, rel=1e-12)
    a = m["assumptions"]
    if ticker == "BRK.B":
        fcfs = [319.73] + [319.73 * (1 + g) for g in a["growth"][:-1]]
        assert d["model"]["warnings"]
        assert all(d["balance_sheet"][k] == 0 for k in ("cash", "investments", "debt"))
    else:
        rev, fcfs = 1000, []
        for g in a["growth"]:
            rev *= 1 + g
            fcfs.append(rev * ((0.60 - 0.05 - 0.30) * (1 - a["tax_rate"]) + 0.012 - 0.015 - 0.01))
    pv = sum(f / (1 + a["wacc"]) ** (i + 0.5) for i, f in enumerate(fcfs))
    pv += fcfs[-1] * 1.03 / (a["wacc"] - 0.03) / (1 + a["wacc"]) ** 4.5
    expected = ((pv + 7090) * 0.9 if ticker == "BRK.B" else pv + 200) / 10
    assert out.base.intrinsic_per_share == pytest.approx(expected, rel=1e-12)
    assert list(out.base.fcff_series.values()) == pytest.approx([f * 1e8 for f in fcfs])


@pytest.mark.parametrize("years", [5, 10])
def test_mid_year_and_year_end_use_same_fcfs_and_correct_terminal_period(years):
    req = request(forecast_years=years)
    mid = service.calculate(req)
    end = service.calculate(req.model_copy(update={"discount_convention": "year_end"}))
    assert mid.base.fcff_series == end.base.fcff_series
    assert mid.base.ev == pytest.approx(end.base.ev * sqrt(1.09))
    fcfs = list(mid.base.fcff_series.values())
    expected = sum(f / 1.09 ** (i + 0.5) for i, f in enumerate(fcfs))
    expected += fcfs[-1] * 1.03 / 0.06 / 1.09 ** (years - 0.5)
    assert mid.base.ev == pytest.approx(expected)


def test_yearly_growth_precedence_matches_sensitivity():
    req = override(request(), "revenue_growth_y1", 0.30, False)
    out = service.calculate(req)
    sens = service.sensitivity(sensitivity_request(req))
    assert out.base.fcff_series["y1"] == pytest.approx(158)
    assert sens.base_intrinsic == pytest.approx(out.base.intrinsic_per_share)


@pytest.mark.parametrize("scalar", ["revenue_cagr", "ebit_margin", "tax_rate", "da_pct_revenue", "capex_pct_revenue", "nwc_pct_revenue"])
def test_scalar_override_replaces_default_year_curve(scalar):
    series = "revenue_growth" if scalar == "revenue_cagr" else scalar
    req = override(request(), series + "_y1", 0.4, False)
    req = override(req, scalar, 0.05)
    inp = service._build_inputs(req, service._assumption_map(req))
    if scalar == "revenue_cagr":
        assert inp.revenue_growth == [0.05] * 5
    else:
        assert getattr(inp, scalar + "_series") == [0.05] * 5
    assert service.sensitivity(sensitivity_request(req)).base_intrinsic == pytest.approx(service.calculate(req).base.intrinsic_per_share)


def test_sparse_yearly_values_do_not_shift_to_first_year():
    req = override(request(), "ebit_margin_y3", 0.40, False)
    out = service.calculate(req)
    assert out.base.fcff_series["y1"] == pytest.approx(126)
    assert out.base.fcff_series["y3"] == pytest.approx(1000 * 1.1 ** 3 * 0.4 * 0.8 - 50)


def test_yearly_tax_and_zero_margin_are_effective():
    req = override(request(), "tax_rate_y2", 0, False)
    out = service.calculate(req)
    assert out.base.fcff_series["y2"] == pytest.approx(192)
    zero = service.calculate(override(req, "ebit_margin", 0))
    assert zero.base.fcff_series["y1"] == -50


def test_manual_wacc_is_identical_in_all_results_and_sensitivity():
    req = override(override(request(), "wacc_mode", 1), "wacc_manual", 0.12)
    out = service.calculate(req)
    assert out.base.wacc == out.metrics["wacc"] == out.wacc_detail["wacc"] == 0.12
    assert service.sensitivity(sensitivity_request(req, x_range=[0.12])).grid[0][0] == pytest.approx(out.base.intrinsic_per_share)


def test_invalid_scenarios_are_reported_without_clamping():
    req = override(override(request(), "wacc", 0.04), "terminal_growth", 0.03)
    out = service.calculate(req)
    assert out.base.wacc == 0.04
    assert out.base.terminal_growth == 0.03
    assert out.bull is None
    assert "WACC" in out.scenario_errors["bull"]
    assert out.probability_weighted_intrinsic is None


@pytest.mark.parametrize("key,value", [("wacc", 0), ("wacc", 0.02), ("terminal_growth", 0.10), ("wacc", float("inf")), ("tax_rate", float("nan"))])
def test_invalid_inputs_rejected(key, value):
    with pytest.raises(ValueError):
        service.calculate(override(request(), key, value))


def test_explicit_scenario_assumptions_are_applied():
    req = request(scenarios={"bull": {"wacc": 0.13, "terminal_growth": 0.01, "ebit_margin": 0.0}})
    out = service.calculate(req)
    assert out.bull.wacc == 0.13
    assert out.bull.terminal_growth == 0.01
    assert out.bull.fcff_series["y1"] == -50


def test_holding_compound_override_and_discount(workbook_models):
    req = DCFCalculateRequest(**build_default_assumptions("BRK.B")["dcf_request"])
    compound = req.model_copy(update={"holding_projection_method": "compound"})
    out = service.calculate(compound)
    assert out.base.fcff_series["y1"] == pytest.approx(319.73 * 1.05 * 1e8)
    discounted = service.calculate(override(compound, "holding_discount", 0.20))
    assert discounted.base.intrinsic_per_share / out.base.intrinsic_per_share == pytest.approx(0.8 / 0.9)
    with pytest.raises(ValueError, match="double count"):
        service.calculate(override(req, "investments", 7090 * 1e8))


@pytest.mark.parametrize("fx", [None, 0, -1, float("inf")])
def test_missing_or_invalid_fx_suppresses_upside(client, monkeypatch, fx):
    from app.providers.tencent import TencentMarketProvider
    monkeypatch.setattr(TencentMarketProvider, "get_usdcny", lambda _: fx)
    data = client.post("/dcf/calculate", json=request(ticker="PDD", currency="CNY").model_dump()).json()
    assert data["currency"] == "CNY"
    assert data["base"]["upside"] is None
    assert not data["price_comparison"]["data_available"]
    assert data["price_comparison"]["market_price"] == 80


def test_fx_conversion_and_same_currency_prices(client, monkeypatch):
    from app.providers.tencent import TencentMarketProvider
    monkeypatch.setattr(TencentMarketProvider, "get_usdcny", lambda _: 7)
    req = request(ticker="PDD", currency="CNY")
    data = client.post("/dcf/calculate", json=req.model_dump()).json()
    assert data["price_comparison"]["valuation_price"] == 560
    assert data["base"]["upside"] == pytest.approx((data["base"]["intrinsic_per_share"] / 560 - 1) * 100)
    monkeypatch.setattr(api.company_service, "get_market", lambda _: {"price": 560, "currency": "CNY"})
    monkeypatch.setattr(TencentMarketProvider, "get_usdcny", lambda _: pytest.fail("Double FX conversion"))
    assert client.post("/dcf/calculate", json=req.model_dump()).json()["price_comparison"]["fx_rate"] == 1


def test_ticker_does_not_silently_load_a_model(client, workbook_models):
    req = request(ticker="BRK.B")
    data = client.post("/dcf/calculate", json=req.model_dump()).json()
    assert data["model_type"] == "OPERATING"
    assert data["base"]["intrinsic_per_share"] == pytest.approx(service.calculate(request()).base.intrinsic_per_share)


def test_default_sensitivity_keeps_workbook_base_point(client, workbook_models):
    defaults = build_default_assumptions("NVDA")
    result = client.get("/dcf/sensitivity?ticker=NVDA").json()
    assert result["x_values"][2] == defaults["assumptions"]["base"]["wacc"]
    assert result["y_values"][2] == defaults["assumptions"]["base"]["tgr"]
    assert result["grid"][2][2] == pytest.approx(defaults["base_intrinsic"])


def test_reverse_dcf_replaces_yearly_curve_and_respects_g_boundary():
    req = override(request(), "revenue_growth_y1", 0.5, False)
    inputs = service._build_inputs(req, service._assumption_map(req))
    target = run_dcf(replace(inputs, revenue_growth=[0.15] * 5)).intrinsic_per_share
    result = service.reverse_dcf(req, target)
    assert result["market_implied_revenue_cagr"] == pytest.approx(0.15, abs=1e-5)
    assert result["market_implied_terminal_growth"] < 0.09
    assert service.reverse_dcf(req, 1e12)["market_implied_revenue_cagr"] is None


def test_invalid_workbook_fails_closed_and_does_not_mutate_cache(workbook_models, monkeypatch):
    from app.services import dcf_defaults
    m = excel.load_model("NVDA")
    saved = deepcopy(m)
    m["assumptions"]["growth"][0] = 99
    assert excel.load_model("NVDA") == saved
    wb = load_workbook(workbook_models["NVDA"])
    wb.worksheets[1]["B31"] = 0
    wb.save(workbook_models["NVDA"])
    wb.close()
    monkeypatch.setattr(dcf_defaults, "get_market_data_provider", lambda: pytest.fail("Remote fallback"))
    defaults = build_default_assumptions("NVDA")
    assert not defaults["available"]
    assert "WACC" in defaults["meta"]["reason"]


def test_currency_is_read_from_workbook_and_market_data_is_not_mixed(workbook_models):
    m = excel.load_model("PDD")
    d = excel.model_to_defaults(m, {"price": 80, "currency": "USD", "market_cap": 123})
    assert d["current_price"] == 600
    assert d["balance_sheet"]["market_cap"] is None
    wb = load_workbook(workbook_models["PDD"])
    wb.worksheets[0]["A2"] = "\u5e01\u79cd: USD"
    wb.save(workbook_models["PDD"])
    wb.close()
    assert excel.load_model("PDD")["currency"] == "USD"


def test_scenario_matrix_clears_yearly_margin_and_reports_invalid_weights():
    from app.dcf.scenario_matrix import MatrixDim, ScenarioMatrixInputs, build_scenario_matrix
    req = override(request(), "ebit_margin_y1", 0.8, False)
    inp = service._build_inputs(req, service._assumption_map(req))
    matrix = build_scenario_matrix(ScenarioMatrixInputs(
        inp, MatrixDim("Growth", [0.1, 0.2, 0.3], [1, 1, 1]),
        MatrixDim("Margin", [0.2, 0.3, 0.4], [1, 1, 1]),
        MatrixDim("WACC", [0.02, 0.09, 0.10], [1, 1, 1]),
    ))
    assert matrix["combinations"][0]["intrinsic_per_share"] is None
    assert matrix["probability_weighted_intrinsic"]["value"] is None
    expected = run_dcf(replace(inp, revenue_growth=[0.1] * 5, ebit_margin=0.2,
                               ebit_margin_series=None)).intrinsic_per_share
    assert matrix["combinations"][1]["intrinsic_per_share"] == pytest.approx(expected)


def test_export_model_reuses_calculate_and_sensitivity(workbook_models, monkeypatch):
    from app.excel.generator import build_model
    monkeypatch.setattr("app.excel.generator.stock_news_service.get_stock_news",
                        lambda *a, **kw: {"data_available": False, "articles": []})
    for ticker in ("NVDA", "BRK.B", "PDD"):
        defaults = build_default_assumptions(ticker)
        model = build_model(ticker)
        assert defaults["dcf_request"]["unit"] == "raw"
        assert model.dcf_result["base"]["intrinsic_per_share"] == pytest.approx(defaults["base_intrinsic"])
        assert model.sensitivity["grid"][2][2] == pytest.approx(defaults["base_intrinsic"])
