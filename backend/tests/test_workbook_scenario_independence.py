"""Real-workbook scenario regression on an isolated copy and temporary database."""
from copy import deepcopy
import hashlib
import shutil
import pytest
from sqlalchemy import create_engine
from app.services import workbook_workspace as workspace


@pytest.fixture
def isolated_nvda(tmp_path, monkeypatch):
    original = workspace.excel_model_service._workbook_path("NVDA")
    if original is None:
        pytest.skip("NVDA workbook unavailable")
    before = hashlib.sha256(original.read_bytes()).hexdigest()
    copied = tmp_path / original.name
    shutil.copy2(original, copied)
    engine = create_engine(f"sqlite:///{tmp_path / 'isolated.db'}")
    monkeypatch.setattr(workspace, "engine", engine)
    monkeypatch.setattr(workspace, "_templates", {})
    monkeypatch.setattr(workspace.excel_model_service, "_workbook_path", lambda ticker: copied if ticker == "NVDA" else None)
    source = workspace.template("NVDA")
    yield source
    assert hashlib.sha256(original.read_bytes()).hexdigest() == before
    assert hashlib.sha256(copied.read_bytes()).hexdigest() == before
    engine.dispose()


def test_real_workbook_three_distinct_drafts_do_not_bleed_or_persist(isolated_nvda):
    source = isolated_nvda
    key = workspace.role(source, "assumptions") + "!B5"
    empty = {name: {} for name in workspace.CASES}
    baseline = workspace.calculate("NVDA", empty)
    original = baseline["cases"]["base"]["metrics"]["intrinsic"]
    assert all(case["metrics"]["intrinsic"] == original for case in baseline["cases"].values())
    cases = deepcopy(empty)
    # Synthetic regression inputs only; never saved or proposed to the user.
    for name, growth in zip(workspace.CASES, (0, .5, 1)):
        cases[name][key] = {"value": growth, "reason": "isolated regression only"}
    result = workspace.calculate("NVDA", cases)
    intrinsic = [result["cases"][name]["metrics"]["intrinsic"] for name in workspace.CASES]
    assert intrinsic[0] < intrinsic[1] < intrinsic[2]
    for name, growth in zip(workspace.CASES, (0, .5, 1)):
        assert result["cases"][name]["valid"]
        assert result["cases"][name]["values"][key] == growth
        solo = deepcopy(empty)
        solo["base"][key] = {"value": growth}
        assert workspace.calculate("NVDA", solo)["cases"]["base"]["metrics"]["intrinsic"] == result["cases"][name]["metrics"]["intrinsic"]
    # Repeat uncached and cached A/B/A; restore formula and default values too.
    source["calculations"].clear()
    recalculated = workspace.calculate("NVDA", cases)
    assert [recalculated["cases"][n]["metrics"]["intrinsic"] for n in workspace.CASES] == intrinsic
    wacc_key = workspace.role(source, "assumptions") + "!B31"
    formula_override = deepcopy(empty)
    formula_override["bear"][wacc_key] = {"value": .15}
    changed = workspace.calculate("NVDA", formula_override)
    assert changed["cases"]["bear"]["metrics"]["intrinsic"] < original
    assert changed["cases"]["base"]["metrics"]["intrinsic"] == original
    source["calculations"].clear()
    restored = workspace.calculate("NVDA", empty)
    assert all(c["metrics"]["intrinsic"] == original for c in restored["cases"].values())
    assert workspace.get_document("NVDA")["revision"] == 0
    assert workspace.get_document("NVDA")["cases"] == empty
    print("ISOLATED_NVDA", {"original": original, "growth_0_0.5_1": intrinsic,
          "wacc_0.15": changed["cases"]["bear"]["metrics"]["intrinsic"], "restored": restored["cases"]["base"]["metrics"]["intrinsic"]})
