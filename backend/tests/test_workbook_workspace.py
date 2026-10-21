import hashlib
import io
from copy import deepcopy
from zipfile import ZipFile

import pytest
from openpyxl import load_workbook
from sqlalchemy import create_engine
from app.services import workbook_workspace as workspace


@pytest.fixture
def model(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'workspace.db'}")
    monkeypatch.setattr(workspace, "engine", engine)
    try:
        source = workspace.template("NVDA")
    except FileNotFoundError:
        pytest.skip("User workbook not available")
    yield source
    engine.dispose()


def test_original_formula_recalculation_and_case_independence(model):
    document = workspace.get_document("NVDA")
    first = workspace.calculate("NVDA", document["cases"])
    assert first["cases"]["base"]["valid"], first["cases"]["base"]["unresolved"]
    cases = deepcopy(document["cases"])
    cases["base"][model["sheets"][1]["name"] + "!B5"] = {"value": 0.5, "reason": "Demand revision"}
    second = workspace.calculate("NVDA", cases)
    assert second["cases"]["base"]["metrics"]["intrinsic"] < first["cases"]["base"]["metrics"]["intrinsic"]
    assert second["cases"]["bull"]["metrics"] == first["cases"]["bull"]["metrics"]
    assert second["cases"]["base"]["valid"]


def test_save_reopen_conflict_history_and_zero(model):
    document = workspace.get_document("NVDA")
    key = model["sheets"][1]["name"] + "!B5"
    document["cases"]["bear"][key] = {"value": 0, "reason": "Zero growth scenario"}
    saved = workspace.save_document("NVDA", 0, document["cases"], "first")
    assert saved["revision"] == 1
    assert workspace.get_document("NVDA")["cases"]["bear"][key]["value"] == 0
    assert workspace.revisions("NVDA")[0]["message"] == "first"
    with pytest.raises(workspace.Conflict):
        workspace.save_document("NVDA", 0, document["cases"])


def test_export_preserves_original_formulas_styles_and_reasons(model):
    before = hashlib.sha256(model["path"].read_bytes()).hexdigest()
    document = workspace.get_document("NVDA")
    assumption = model["sheets"][1]["name"]
    document["cases"]["base"][assumption + "!B5"] = {"value": 0.5, "reason": "Updated investment thesis"}
    document["cases"]["base"]["利润表!B4"] = {"reason": "Audited filing source https://www.sec.gov/"}
    saved = workspace.save_document("NVDA", 0, document["cases"])
    content, name = workspace.export_original("NVDA", "base", saved["revision"])
    formulas = load_workbook(io.BytesIO(content), data_only=False)
    values = load_workbook(io.BytesIO(content), data_only=True)
    try:
        assert name == "DCF_NVDA_base_r1.xlsx"
        assert formulas.sheetnames == [sheet["name"] for sheet in model["sheets"]]
        assert formulas[assumption]["B5"].value == 0.5
        assert formulas[assumption]["C5"].value == "Updated investment thesis"
        assert "Audited filing source" in formulas["利润表"]["B4"].comment.text
        for cell in model["cells"].values():
            if cell["formula"]:
                assert formulas[cell["sheet"]][cell["address"]].value == cell["formula"]
        expected = workspace.calculate("NVDA", saved["cases"])["cases"]["base"]["metrics"]["intrinsic"]
        assert values.worksheets[0]["B6"].value == pytest.approx(expected)
        with ZipFile(io.BytesIO(content)) as exported, ZipFile(io.BytesIO(model["bytes"])) as original:
            assert exported.read("xl/styles.xml") == original.read("xl/styles.xml")
        assert hashlib.sha256(model["path"].read_bytes()).hexdigest() == before
    finally:
        formulas.close(); values.close()


@pytest.mark.parametrize("value", [float("nan"), float("inf"), True, "0.5"])
def test_invalid_numeric_override_is_rejected(model, value):
    cases = {case: {} for case in workspace.CASES}
    cases["base"][model["sheets"][1]["name"] + "!B5"] = {"value": value}
    with pytest.raises(ValueError):
        workspace.validate_cases(model, cases)


def test_unknown_cell_and_path_rejected(model):
    with pytest.raises(ValueError):
        workspace.get_document("../NVDA")
    with pytest.raises(ValueError):
        workspace.validate_cases(model, {"bear": {}, "base": {"Unknown!A1": {"value": 3}}, "bull": {}})


def test_ratios_use_statement_rows_not_duplicate_dcf_labels(model):
    result = workspace.calculate("NVDA", {case: {} for case in workspace.CASES})["cases"]["base"]
    values = result["values"]
    for index, row in enumerate(result["ratios"]):
        col = chr(ord("B") + index)
        assert row["metrics"]["FCF 利润率"]["value"] == pytest.approx(values[f"现金流量表!{col}9"] / values[f"利润表!{col}4"])
        if index:
            previous = chr(ord(col) - 1)
            average_assets = (values[f"资产负债表!{col}13"] + values[f"资产负债表!{previous}13"]) / 2
            assert row["metrics"]["ROA"]["value"] == pytest.approx(values[f"利润表!{col}13"] / average_assets)


def test_monitor_persists_datetime_and_deduplicates_saved_base_alerts(model, monkeypatch):
    from datetime import datetime, timezone
    from app.services import workbook_monitor as monitor
    workspace.metadata.create_all(workspace.engine)
    monkeypatch.setattr(monitor, "quote", lambda *args: {"price": 1.0, "valuation_price": 1.0, "currency": "USD", "market_time": datetime.now(timezone.utc)})
    for _ in range(2):
        snapshot = monitor.process_model({"ticker": "NVDA", "currency": "USD"})
    assert snapshot["below_base"]
    assert isinstance(snapshot["market_time"], str)
    assert len(monitor.recent_events()) == 1
    monkeypatch.setattr(monitor, "quote", lambda *args: {"price": None, "valuation_price": None})
    assert not monitor.process_model({"ticker": "NVDA", "currency": "USD"})["below_base"]
    monkeypatch.setattr(monitor, "quote", lambda *args: {"price": 1.0, "valuation_price": 1.0, "currency": "USD"})
    monitor.process_model({"ticker": "NVDA", "currency": "USD"})
    assert len(monitor.recent_events()) == 1
