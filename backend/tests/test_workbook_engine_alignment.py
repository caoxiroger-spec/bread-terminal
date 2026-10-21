"""引擎口径与原始工作簿公式链对齐。

原工作簿: PBT = 营业利润 - 利息及其他非经营(净), 所得税按 PBT 计, 预测期该项按基准年常数延续
(利润表!G10=F10; PDD 为 G10=0)。引擎必须复现这一口径, 否则公司子页面与首页 Workbench 数字不一致。
"""
from __future__ import annotations

import pytest

from app.dcf.engine import DCFInputs, run_dcf
from app.services import excel_model_service as excel

# LibreOffice headless 重算原工作簿得到的 估值摘要!B6 (2026-10-21 核对)。
LIBREOFFICE_INTRINSIC = {
    "AAPL": 147.059844268397, "ARM": 60.0503351729431, "BRK.B": 529.389784827009,
    "GLW": 43.9277870141661, "GOOG": 184.289883874672, "MRVL": 79.4984406559679,
    "MSFT": 368.066427993322, "MU": 1581.11367281716, "NVDA": 189.10556125405,
    "PDD": 1700.6532974252, "TSLA": -39.7756829628886, "TSM": 95.5436863195028,
}


def _inputs(**overrides):
    base = dict(base_revenue=1000.0, base_ebit=300.0, base_da=30.0, base_capex=50.0, base_nwc_change=20.0,
                revenue_growth=[0.1] * 5, ebit_margin=0.3, tax_rate=0.2, da_pct_revenue=0.03,
                capex_pct_revenue=0.05, nwc_pct_revenue=0.02, wacc=0.1, terminal_growth=0.03,
                diluted_shares=100.0, discount_convention="mid_year")
    base.update(overrides)
    return DCFInputs(**base)


def test_zero_non_operating_expense_is_standard_fcff():
    assert run_dcf(_inputs()).fcff_series == run_dcf(_inputs(non_operating_expense=0.0)).fcff_series


def test_non_operating_expense_is_deducted_before_tax_every_year():
    plain, adjusted = run_dcf(_inputs()), run_dcf(_inputs(non_operating_expense=-90.0))
    for a, b in zip(plain.fcff_series, adjusted.fcff_series):
        # 负值 = 非经营收益, 税后增加现金流 90 × (1 - 0.2)
        assert b - a == pytest.approx(90.0 * 0.8)


def test_model_request_carries_workbook_non_operating_line(workbook_models):
    model = excel.load_model("NVDA")
    assert model["historical"]["non_operating_expense_100m"] == 0.0
    keys = {item["key"]: item["value"] for item in excel.model_to_request(model)["assumptions"]}
    assert keys["non_operating_expense"] == 0.0


def test_unsupported_non_operating_forecast_fails_closed(workbook_models, monkeypatch):
    from openpyxl import load_workbook

    path = workbook_models["NVDA"]
    wb = load_workbook(path)
    wb.worksheets[2]["F10"], wb.worksheets[2]["G10"] = -5.0, "=F10*1.1"
    wb.save(path)
    monkeypatch.setattr(excel, "_CACHE", {})
    assert excel.load_model("NVDA")["available"] is False


@pytest.mark.parametrize("ticker", sorted(LIBREOFFICE_INTRINSIC))
def test_engine_matches_libreoffice_recalculation(real_workbooks, ticker):
    model = excel.load_model(ticker)
    if ticker not in {"NVDA", "MRVL"} and model is None:
        pytest.skip(f"{ticker} workbook not present")
    assert model and model["available"], model
    assert model["valuation"]["intrinsic_per_share"] == pytest.approx(LIBREOFFICE_INTRINSIC[ticker], rel=1e-9)
