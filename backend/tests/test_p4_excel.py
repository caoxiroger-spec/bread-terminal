"""Focused export regressions: effective defaults, model parity, and source integrity."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime
import hashlib
from pathlib import Path
import time

import pytest
from openpyxl import load_workbook

from app.config import settings
from app.dcf.engine import compute_enterprise_value
from app.excel.audit import run_audit
from app.excel.builder import build_workbook
from app.excel.generator import build_model, generate, generate_from_model
from app.schemas.dcf import DCFCalculateRequest
from app.services import company_service, dcf_defaults, dcf_service, excel_service, stock_news_service


EXPECTED_SHEETS = [
    "Cover", "Summary", "Assumptions", "Historical Financials", "Forecast",
    "DCF", "WACC", "Sensitivity", "Scenarios", "Valuation",
    "Market Data", "Stock News", "Sources",
]


@pytest.fixture(autouse=True)
def offline_export(monkeypatch, tmp_path):
    original_defaults = dcf_defaults.build_default_assumptions
    amounts = dict(revenue_cagr=0.10, ebit_margin=0.24, tax_rate=0.21,
                   da_pct_revenue=0.025, capex_pct_revenue=0.04, nwc_pct_revenue=0.015,
                   wacc=0.09, terminal_growth=0.025, diluted_shares=200_000_000,
                   cash=20_000_000, debt=10_000_000, investments=5_000_000, minority_interest=1_000_000)
    curves = {
        "revenue_growth": [0.1, 0.08, 0.06, 0.04, 0.02],
        "ebit_margin": [0.24, 0.23, 0.22, 0.21, 0.20],
        "tax_rate": [0.19, 0.20, 0.21, 0.22, 0.23],
        "da_pct_revenue": [0.025, 0.024, 0.023, 0.022, 0.021],
        "capex_pct_revenue": [0.04, 0.038, 0.036, 0.034, 0.032],
        "nwc_pct_revenue": [0.015, 0.013, 0.011, 0.009, 0.007],
    }
    for key, values in curves.items():
        amounts.update({f"{key}_y{i+1}": value for i, value in enumerate(values)})
    body = dict(ticker="NVDA", unit="raw", currency="USD", forecast_years=5,
                model_type="OPERATING", discount_convention="mid_year", holding_projection_method="compound",
                base_revenue=1_000_000_000, base_ebit=240_000_000, base_da=25_000_000,
                base_capex=40_000_000, base_nwc_change=15_000_000,
                assumptions=[dict(key=k, value=v, source="excel_model") for k, v in amounts.items()])
    defaults = dict(ticker="NVDA", available=True, dcf_request=body, currency="USD", quote_currency="USD",
                    current_price=25.0, model={"base_year": "FY26"},
                    meta={"source": "excel_model", "workbook_path": "linked-original.xlsx"})
    calls = []

    def forbidden(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("Export must not fetch company/financial/estimate providers")

    for name in ("get_profile", "get_market", "get_financials", "get_estimates"):
        monkeypatch.setattr(company_service, name, forbidden)
    monkeypatch.setattr(dcf_defaults, "build_default_assumptions", lambda ticker: defaults)
    monkeypatch.setattr(stock_news_service, "get_stock_news", lambda ticker, days=7, limit=30: {
        "data_available": True, "retrieved_at": "2026-09-09T04:00:00+00:00", "stale": False,
        "articles": [{"title": "Fixture earnings release", "summary": "Revenue rose 12%.",
                      "source": "Fixture issuer", "published_at": "2026-09-09T10:30:00+08:00",
                      "summary_basis": "feed_excerpt", "url": "https://example.com/earnings"}],
    })
    monkeypatch.setattr(settings, "export_output_dir", str(tmp_path))
    yield {"defaults": defaults, "original_defaults": original_defaults, "provider_calls": calls}
    assert calls == []


@pytest.fixture
def model():
    return build_model("NVDA")


def cell_for(ws, label, column=3):
    for row in ws.iter_rows():
        if len(row) > 1 and row[1].value == label:
            return ws.cell(row[0].row, column)
    raise AssertionError(f"{label!r} not found on {ws.title}")


def test_workbook_has_13_sheets(model):
    assert build_workbook(model).sheetnames == EXPECTED_SHEETS


def test_model_uses_lossless_defaults(model, offline_export):
    req = DCFCalculateRequest(**offline_export["defaults"]["dcf_request"])
    expected = dcf_service.calculate(req, price=25).model_dump()
    assert model.dcf_result == expected
    assert model.dcf_result["forecast_years"] == 5
    assert model.dcf_result["discount_convention"] == "mid_year"
    assert model.sensitivity["base_intrinsic"] == pytest.approx(expected["base"]["intrinsic_per_share"])
    assert model.sensitivity["grid"][2][2] == pytest.approx(expected["base"]["intrinsic_per_share"])
    assert model.is_demo() is False


@pytest.mark.parametrize("unit, divisor", [("raw", 1), ("millions", 1e6), ("billions", 1e9)])
def test_export_units_full_precision_and_midyear_reconcile(unit, divisor):
    model = build_model("NVDA", unit=unit)
    wb = build_workbook(model)
    base = model.dcf_result["base"]
    forecast = model.scenario_series["base"]
    ws = wb["Forecast"]
    for col, year in enumerate(range(1, 6), 4):
        key = str(year)
        assert ws.cell(5, col).value == pytest.approx(forecast["revenue"][key] / divisor)
        assert ws.cell(6, col).value == pytest.approx(forecast["ebit"][key] / divisor)
        assert ws.cell(7, col).value == forecast["tax_rate"][key]
        assert ws.cell(12, col).value == pytest.approx(forecast["fcff"][key] / divisor)
        nopat, da, capex, nwc = [ws.cell(row, col).value for row in (8, 9, 10, 11)]
        assert ws.cell(12, col).value == pytest.approx(nopat + da - capex - nwc)
        assert wb["DCF"].cell(year + 4, 4).value == pytest.approx((1 + base["wacc"]) ** -(year - 0.5))
        assert wb["DCF"].cell(year + 4, 5).value == pytest.approx(forecast["pv_fcff"][key] / divisor)
    assert ws["D4"].value == "2027"
    pv = sum(wb["DCF"].cell(row, 5).value for row in range(5, 10))
    assert cell_for(wb["DCF"], "PV of FCFF (sum)", 5).value == pytest.approx(pv)
    assert pv + cell_for(wb["DCF"], "PV(TV)").value == pytest.approx(base["ev"] / divisor)
    assert cell_for(wb["Summary"], "EV").value == pytest.approx(base["ev"] / divisor)
    assert cell_for(wb["Scenarios"], "EV").value == pytest.approx(base["ev"] / divisor)
    assert cell_for(wb["Summary"], "内在价值/股").value == base["intrinsic_per_share"]
    assert cell_for(wb["DCF"], "内在价值/股 (USD)").value == base["intrinsic_per_share"]
    assert cell_for(wb["Historical Financials"], "营收").value == pytest.approx(1e9 / divisor)
    assert cell_for(wb["Assumptions"], "base_revenue").value == pytest.approx(1e9 / divisor)
    assert cell_for(wb["Assumptions"], "forecast_years").number_format == "#,##0"
    assert cell_for(wb["Assumptions"], "diluted_shares").value == 200e6
    assert cell_for(wb["Summary"], "Base 上行空间").value == pytest.approx(base["upside"] / 100)
    assert cell_for(wb["Scenarios"], "上行空间").value == pytest.approx(base["upside"] / 100)
    assert cell_for(wb["DCF"], "上行空间").value == pytest.approx(base["upside"] / 100)


def test_scalar_and_sparse_year_overrides_keep_zeros_and_alignment(offline_export):
    defaults_before = deepcopy(offline_export["defaults"])
    overrides = {"revenue_cagr": 0.0, "revenue_growth_y3": 0.13, "ebit_margin": 0.0,
                 "ebit_margin_y3": 0.41, "tax_rate": 0, "tax_rate_y3": 0.123456789,
                 "base_da": 0, "base_capex": 0, "base_nwc_change": 0,
                 "cash": 0, "debt": 0, "terminal_growth": 0}
    before = dict(overrides)
    model = build_model("NVDA", assumptions=overrides)
    assert overrides == before
    assert offline_export["defaults"] == defaults_before
    a = model.assumptions
    for key, value in overrides.items():
        assert a[key] == value
    assert "ebit_margin_y1" not in a
    series = model.scenario_series["base"]
    assert list(series["revenue"].values()) == pytest.approx([1e9, 1e9, 1.13e9, 1.13e9, 1.13e9])
    assert list(series["ebit"].values()) == pytest.approx([0, 0, 1.13e9 * 0.41, 0, 0])
    assert list(series["tax_rate"].values()) == [0, 0, 0.123456789, 0, 0]
    wb = build_workbook(model)
    assert wb["Forecast"]["F7"].value == 0.123456789
    assert cell_for(wb["DCF"], "终值增长率 (g)").value == 0
    assert run_audit(model)["summary"]["fail"] == 0


def test_homepage_full_payload_preserves_all_yearly_assumptions(offline_export):
    body = deepcopy(offline_export["defaults"]["dcf_request"])
    asm = {a["key"]: a["value"] for a in body["assumptions"]}
    asm.update({k: v for k, v in body.items() if k.startswith("base_") or k == "forecast_years"})
    asm.update(base_revenue=900_000_000, base_ebit=100_000_000, diluted_shares=175_000_000,
               capex_pct_revenue_y3=0.07654321, ebit_margin_y4=0.32109876, forecast_years=7)
    model = build_model("NVDA", assumptions=asm)
    for key, value in asm.items():
        assert model.assumptions[key] == value
    assert len(model.scenario_series["base"]["fcff"]) == 7
    assert model.sensitivity["forecast_years"] == 7
    assert model.sensitivity["base_intrinsic"] == pytest.approx(model.dcf_result["base"]["intrinsic_per_share"])
    assert build_workbook(model)["Forecast"]["C5"].value == 900
    assert build_workbook(model)["Historical Financials"]["C5"].value == 1000


@pytest.mark.parametrize("bad", [
    {"wacc": 0.10, "terminal_growth": 0.12}, {"wacc": 0.09, "terminal_growth": 0.09},
    {"wacc": 0}, {"wacc": -0.1}, {"wacc": float("nan")}, {"terminal_growth": float("inf")},
    {"terminal_growth": -1}, {"diluted_shares": 0}, {"forecast_years": 5.5},
])
def test_invalid_inputs_fail_without_adjustment_or_output(bad, tmp_path):
    with pytest.raises(ValueError):
        generate("NVDA", assumptions=bad, output_dir=str(tmp_path))
    assert not list(tmp_path.glob("*.xlsx"))


def test_manual_wacc_remains_effective_in_sensitivity():
    model = build_model("NVDA", assumptions={"wacc_mode": 1, "wacc_manual": 0.123456789})
    assert model.dcf_result["base"]["wacc"] == 0.123456789
    assert model.sensitivity["base_intrinsic"] == pytest.approx(model.dcf_result["base"]["intrinsic_per_share"])
    assert cell_for(build_workbook(model)["WACC"], "WACC").value == 0.123456789
    assert run_audit(model)["summary"]["fail"] == 0


def test_negative_terminal_growth_is_valid():
    model = build_model("NVDA", assumptions={"terminal_growth": -0.015})
    assert cell_for(build_workbook(model)["DCF"], "终值增长率 (g)").value == -0.015
    assert run_audit(model)["summary"]["fail"] == 0


@pytest.mark.parametrize("scenario", ["bull", "bear"])
def test_selected_scenario_matches_forecast_dcf_and_summary(scenario):
    model = build_model("NVDA", scenario=scenario)
    result = model.dcf_result[scenario]
    wb = build_workbook(model)
    assert wb["Forecast"]["D12"].value == pytest.approx(result["fcff_series"]["y1"] / 1e6)
    assert cell_for(wb["DCF"], "WACC").value == result["wacc"]
    assert cell_for(wb["DCF"], "终值增长率 (g)").value == result["terminal_growth"]
    assert cell_for(wb["DCF"], "内在价值/股 (USD)").value == result["intrinsic_per_share"]
    assert cell_for(wb["Summary"], "内在价值/股", 4 if scenario == "bull" else 5).value == result["intrinsic_per_share"]


def test_small_upside_is_always_percentage_points(offline_export):
    base = build_model("NVDA").dcf_result["base"]["intrinsic_per_share"]
    offline_export["defaults"]["current_price"] = base / 1.005
    model = build_model("NVDA")
    assert model.dcf_result["base"]["upside"] == pytest.approx(0.5)
    assert cell_for(build_workbook(model)["Summary"], "Base 上行空间").value == pytest.approx(0.005)
    assert run_audit(model)["summary"]["fail"] == 0


def test_currency_cannot_be_relabelled_without_conversion():
    with pytest.raises(ValueError, match="verified FX"):
        build_model("NVDA", assumptions={"currency": "CNY"})


def test_year_end_override_uses_same_engine_convention():
    model = build_model("NVDA", assumptions={"discount_convention": "year_end"})
    wb = build_workbook(model)
    assert wb["DCF"]["D5"].value == pytest.approx(1 / 1.09)
    assert model.sensitivity["base_intrinsic"] == pytest.approx(model.dcf_result["base"]["intrinsic_per_share"])


def test_holding_model_and_legacy_brk_projection(offline_export):
    defaults = offline_export["defaults"]
    defaults["dcf_request"].update(model_type="HOLDING", holding_projection_method="base_relative")
    overrides = {"operating_profit_base": 45e9, "portfolio_value": 300e9, "holding_discount": 0.15,
                 "cash": 0, "debt": 0, "investments": 0, "minority_interest": 0}
    model = build_model("BRK.B", assumptions=overrides)
    base = model.dcf_result["base"]
    values = list(model.scenario_series["base"]["fcff"].values())
    assert values == pytest.approx([45e9, 45e9 * 1.1, 45e9 * 1.08, 45e9 * 1.06, 45e9 * 1.04])
    calc = compute_enterprise_value(values, base["wacc"], base["terminal_growth"], "mid_year")
    assert base["ev"] == pytest.approx(calc["enterprise_value"] + 300e9)
    assert base["equity_value"] == pytest.approx(base["ev"] * 0.85)
    assert model.sensitivity["base_intrinsic"] == pytest.approx(base["intrinsic_per_share"])
    wb = build_workbook(model)
    assert cell_for(wb["DCF"], "Portfolio Value").value == 300_000
    assert cell_for(wb["DCF"], "Holding Discount").value == 0.15
    assert "revenue" not in model.scenario_series["base"]
    assert wb["Forecast"]["D5"].value == 45000
    assert run_audit(model)["summary"]["fail"] == 0


def test_pdd_cny_workbook_price_not_usd_quote(offline_export):
    defaults = offline_export["defaults"]
    defaults["currency"] = defaults["dcf_request"]["currency"] = "CNY"
    defaults["quote_currency"] = "USD"
    defaults["meta"].update(model_current_price=175, live_market_price=25, live_market_currency="USD")
    defaults["current_price"] = 175
    model = build_model("PDD")
    assert model.currency == model.market["currency"] == "CNY"
    assert model.market["price"] == 175
    assert model.dcf_result["base"]["upside"] == pytest.approx((model.dcf_result["base"]["intrinsic_per_share"] / 175 - 1) * 100)
    assert model.sensitivity["currency"] == "CNY"
    assert cell_for(build_workbook(model)["DCF"], "内在价值/股 (CNY)").value == model.dcf_result["base"]["intrinsic_per_share"]


def test_cross_currency_price_comparison_is_not_fabricated(offline_export):
    defaults = offline_export["defaults"]
    defaults["currency"] = defaults["dcf_request"]["currency"] = "CNY"
    defaults["meta"]["source"] = "yfinance"
    model = build_model("PDD")
    assert model.market["currency"] == "USD"
    assert model.dcf_result["base"]["upside"] is None
    assert run_audit(model)["summary"]["fail"] == 0


def test_news_preserves_summary_source_utc_and_safe_links(model, tmp_path):
    result = generate_from_model(model, output_dir=str(tmp_path))
    with Path(result["file_path"]).open("rb") as handle:
        wb = load_workbook(handle, data_only=False)
        assert wb.sheetnames == EXPECTED_SHEETS
        ws = wb["Stock News"]
        assert ws["B8"].value == "Fixture earnings release"
        assert ws["C8"].value == "Revenue rose 12%."
        assert ws["D8"].value == "Fixture issuer"
        assert ws["E8"].value == datetime(2026, 9, 9, 2, 30)
        assert ws["F8"].value == "feed_excerpt"
        assert ws["G8"].hyperlink.target == "https://example.com/earnings"
        assert all(c.data_type != "f" for row in ws for c in row)
        wb.close()


def test_external_news_is_text_not_excel_formula(model):
    model.stock_news["articles"][0].update(title='=HYPERLINK("https://example.com","click")',
                                         summary="=1+1", url="javascript:alert(1)")
    ws = build_workbook(model)["Stock News"]
    assert ws["B8"].data_type == ws["C8"].data_type == "s"
    assert ws["G8"].hyperlink is None


def test_news_failure_does_not_use_x_or_block_export(monkeypatch):
    def unavailable(*args, **kwargs):
        raise TimeoutError("news provider unavailable")
    monkeypatch.setattr(stock_news_service, "get_stock_news", unavailable)
    model = build_model("NVDA", x_posts=[{"text": "Fake X post"}], x_summary={"score": 99})
    ws = build_workbook(model)["Stock News"]
    assert model.stock_news["data_available"] is False
    assert ws["C4"].value == "unavailable"
    assert "Fake X post" not in str(list(ws.values))
    assert model.dcf_result["base"]


def test_unavailable_defaults_fail_before_news(offline_export, monkeypatch):
    offline_export["defaults"].update(available=False, meta={"reason": "Original workbook invalid"})
    def forbidden(*args, **kwargs):
        pytest.fail("News must not run before validation")
    monkeypatch.setattr(stock_news_service, "get_stock_news", forbidden)
    with pytest.raises(ValueError, match="Original workbook invalid"):
        build_model("NVDA")


def test_invalid_sensitivity_is_not_silently_dropped():
    with pytest.raises(ValueError):
        build_model("NVDA", sensitivity_x_range=[0.01], sensitivity_y_range=[0.02])


def test_audit_catches_corrupt_ev_and_forecast(model):
    model.dcf_result["base"]["ev"] *= 1.1
    model.scenario_series["base"]["fcff"]["3"] *= 1.2
    audit = run_audit(model)
    assert any(item["status"] == "fail" and "ev reconciliation" in item["message"] for item in audit["items"])
    assert any(item["status"] == "fail" and "Forecast FCFF" in item["message"] for item in audit["items"])


def test_failed_audit_cannot_publish_a_workbook(model, tmp_path):
    model.dcf_result["base"]["ev"] *= 1.1
    with pytest.raises(ValueError, match="audit failed"):
        generate_from_model(model, str(tmp_path))
    assert not list(tmp_path.glob("*.xlsx"))


def test_audit_catches_empty_fcff(model):
    model.dcf_result["base"]["fcff_series"] = {}
    assert any("FCFF" in it["message"] and it["status"] == "warn" for it in run_audit(model)["items"])


def test_create_export_job_roundtrip():
    file_id = excel_service.create_export_job("NVDA")
    for _ in range(100):
        status = excel_service.get_export_status(file_id)
        if status["status"] in ("completed", "failed"):
            break
        time.sleep(0.02)
    assert status["status"] == "completed", status
    assert status["data_available"] is True
    assert status["is_demo"] is False
    assert status["sheets"] == EXPECTED_SHEETS
    assert "file_path" not in status
    exported = excel_service.get_export_file_path(file_id)
    assert exported is not None and exported.is_file()


def test_export_invalid_assumptions_report_failed_job():
    file_id = excel_service.create_export_job("NVDA", assumptions={"wacc": 0.01, "terminal_growth": 0.02})
    for _ in range(100):
        status = excel_service.get_export_status(file_id)
        if status["status"] in ("completed", "failed"):
            break
        time.sleep(0.02)
    assert status["status"] == "failed", status
    assert status["data_available"] is False
    assert "WACC" in status["error"]


def test_get_export_status_not_found():
    assert excel_service.get_export_status("nonexistent")["status"] == "not_found"


def test_export_does_not_overwrite_concurrent_download(model, tmp_path):
    first = generate_from_model(model, str(tmp_path))
    second = generate_from_model(model, str(tmp_path))
    assert first["file_path"] != second["file_path"]
    assert len(list(tmp_path.glob("*.xlsx"))) == 2


@pytest.mark.parametrize("ticker,currency,kind", [
    ("NVDA", "USD", "OPERATING"), ("BRK.B", "USD", "HOLDING"), ("PDD", "CNY", "OPERATING"),
])
def test_real_linked_workbook_parity_and_unchanged_source(ticker, currency, kind, offline_export, monkeypatch, tmp_path):
    from app.services.excel_model_service import _workbook_path
    path = _workbook_path(ticker)
    if path is None:
        pytest.skip("User-linked workbook not present on this machine")
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    stamp = path.stat().st_mtime_ns
    monkeypatch.setattr(dcf_defaults, "build_default_assumptions", offline_export["original_defaults"])
    defaults = dcf_defaults.build_default_assumptions(ticker)
    model = build_model(ticker)
    assert model.currency == currency
    assert model.dcf_result["model_type"] == kind
    assert model.dcf_result["forecast_years"] == 5
    assert model.dcf_result["discount_convention"] == "mid_year"
    assert model.dcf_result["base"]["intrinsic_per_share"] == pytest.approx(defaults["base_intrinsic"], rel=1e-10)
    assert model.sensitivity["base_intrinsic"] == pytest.approx(defaults["base_intrinsic"], rel=1e-10)
    assert run_audit(model)["summary"]["fail"] == 0
    result = generate_from_model(model, str(tmp_path))
    with Path(result["file_path"]).open("rb") as handle:
        wb = load_workbook(handle, data_only=True)
        assert cell_for(wb["DCF"], f"内在价值/股 ({currency})").value == pytest.approx(defaults["base_intrinsic"], rel=1e-10)
        assert wb.sheetnames == EXPECTED_SHEETS
        wb.close()
    assert path.stat().st_mtime_ns == stamp
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before
