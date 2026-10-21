from app.services.dcf_defaults import build_default_assumptions
from app.services.excel_model_service import list_models, load_model
import pytest

pytestmark = pytest.mark.usefixtures("workbook_models")


def test_active_excel_model_is_read_for_operating_ticker():
    model = load_model("NVDA")
    assert model is not None
    assert model["available"] is True
    assert model["model_type"] == "OPERATING"
    assert model["assumptions"]["growth"][:2] == [0.75, 0.30]
    assert model["valuation"]["data_available"] is True
    assert model["valuation"]["intrinsic_per_share"] > 0


def test_holding_model_uses_portfolio_value_and_discount():
    model = load_model("BRK.B")
    assert model is not None
    assert model["model_type"] == "HOLDING"
    assert model["assumptions"]["portfolio_value_100m"] == 7090
    assert model["valuation"]["intrinsic_per_share"] > 0


def test_defaults_are_populated_from_workbook_and_keep_rmb_currency():
    defaults = build_default_assumptions("PDD")
    assert defaults["available"] is True
    assert defaults["currency"] == "CNY"
    assert defaults["meta"]["source"].startswith("excel_model")
    assert defaults["model"]["workbook_name"].startswith("DCF_PDD_")
    assert defaults["assumptions"]["base"]["tax_rate"] == 0.18


def test_active_model_inventory_contains_expected_workbooks():
    models = {item["ticker"] for item in list_models()}
    assert {"NVDA", "BRK.B", "PDD", "AAPL"}.issubset(models)
