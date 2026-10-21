"""A 股模板(优彩资源 002998.SZ)接入:按表名/标签解析,引擎复现不了时如实标记,Workbench 仍用原公式计算。"""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from openpyxl import Workbook
from sqlalchemy import create_engine

from app.config import settings
from app.services import excel_model_service as excel
from app.services import workbook_workspace as workspace

ASHARE_NAMES = ("DCF_002998_SZ_估值模型.xlsx", "DCF_优彩资源_估值模型2026.8.21.xlsx")  # 整理后 / 整理前的文件名
LIBREOFFICE_INTRINSIC = 12.0192043261606  # 估值摘要!B6,LibreOffice 重算(2026-10-21)


@pytest.mark.parametrize("raw, expected", [
    ("brk_b", "BRK.B"), ("BRK-B", "BRK.B"), ("002998_SZ", "002998.SZ"), ("002998.SZ", "002998.SZ"),
    ("600519_sh", "600519.SH"), ("0700_HK", "0700.HK"), ("NVDA", "NVDA"),
])
def test_canonical_ticker_restores_exchange_suffix(raw, expected):
    assert excel._canonical_ticker(raw) == expected
    assert excel._ticker_folder(raw) == expected.replace(".", "_")


@pytest.fixture
def ashare_root(tmp_path, monkeypatch):
    base = settings.excel_model_dir()
    found = next((p for root in (base, base.parent) if root.is_dir() for name in ASHARE_NAMES for p in root.rglob(name)
                  if "_archive" not in p.parts), None)
    if found is None:
        pytest.skip(f"需要 {ASHARE_NAMES[0]}(dcf-valuation-models 仓库)")
    folder = tmp_path / "002998_SZ"
    folder.mkdir()
    shutil.copy(found, folder / "DCF_002998_SZ_估值模型.xlsx")
    monkeypatch.setattr(settings, "excel_model_root", str(tmp_path))
    monkeypatch.setattr(excel, "_CACHE", {})
    monkeypatch.setattr(workspace, "_templates", {})
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setattr(workspace, "engine", engine)
    monkeypatch.setattr(workspace, "MODEL_STORAGE", tmp_path / "models")
    yield tmp_path
    engine.dispose()


def test_ashare_workbook_is_listed_but_engine_fails_closed(ashare_root):
    model = excel.load_model("002998.SZ")
    assert model["currency"] == "CNY" and model["unit_scale"] == 1e4 and model["model_type"] == "OPERATING"
    assert model["assumptions"]["growth"][0] == pytest.approx(0.0547)
    assert model["assumptions"]["model_current_price"] == 7.73
    assert model["assumptions"]["shares_100m"] == pytest.approx(35481.87)
    # 逐年绝对 D&A/CapEx、市值加权 WACC 不是引擎能复现的口径:不估算,如实不可用。
    assert model["available"] is False and model["valuation"]["data_available"] is False
    assert any("WACC" in warning for warning in model["audit"]["warnings"])
    rows = {row["ticker"]: row for row in excel.list_models()}
    assert rows["002998.SZ"]["engine_available"] is False and rows["002998.SZ"]["error"]


def test_ashare_workbench_uses_original_formulas(ashare_root):
    source = workspace.template("002998.SZ")
    assert source["roles"] == {"summary": "估值摘要", "assumptions": "估值假设", "income": "利润表"}
    assert source["cells"]["估值假设!B40"]["reason"].startswith("2026-08-19")
    result = workspace.calculate("002998.SZ")["cases"]["base"]
    assert result["valid"] and not result["errors"] and not result["unresolved"]
    assert result["metrics"]["intrinsic"] == pytest.approx(LIBREOFFICE_INTRINSIC, rel=1e-9)
    assert result["metrics"]["wacc"] == pytest.approx(0.0744566887753282, rel=1e-9)
    content, name = workspace.export_original("002998.SZ", "base", 0)
    assert name == "DCF_002998.SZ_base_r0.xlsx" and content[:2] == b"PK"


def test_label_lookup_survives_inserted_sheet_and_shifted_rows(tmp_path, monkeypatch):
    """模板之外的布局:多一张前置表、假设行下移,仍按标签找到参数。"""
    wb = Workbook()
    wb.active.title = "估值摘要"
    wb.active["A2"] = "代码: TEST  |  币种: 美元"
    wb.create_sheet("业绩预测")
    a = wb.create_sheet("估值假设")
    rows = [("FY+1 收入增长率", 0.1), ("FY+2 收入增长率", 0.1), ("FY+3 收入增长率", 0.1), ("FY+4 收入增长率", 0.1),
            ("FY+5 收入增长率", 0.1), ("毛利率", 0.6), ("研发费用率", 0.1), ("销售管理费用率", 0.1),
            ("营业利润率（计算）", "=B9-B10-B11"), ("有效税率", 0.2), ("折旧摊销/收入", 0.03), ("资本支出/收入", 0.05),
            ("营运资本变动/收入", 0.01), ("无风险利率 (Rf)", 0.04), ("股权风险溢价 (ERP)", 0.05), ("Beta", 1.0),
            ("股权成本 (Ke)", "=B17+B19*B18"), ("税前债务成本 (Kd)", 0.05), ("债务权重 (D/D+E)", 0.0),
            ("WACC", 0.09), ("永续增长率 (g)", 0.02), ("当前股价", 50.0), ("流通股本 (亿股)", 10.0), ("净债务 (亿)", 0.0)]
    for row, (label, value) in enumerate(rows, start=4):
        a[f"A{row}"], a[f"B{row}"] = label, value
    income = wb.create_sheet("利润表")
    income["A1"], income["F3"], income["F4"], income["F10"], income["G10"] = "利润表 (单位：亿美元)", "FY25", 100.0, -2.0, "=F10"
    folder = tmp_path / "TEST"
    folder.mkdir()
    wb.save(folder / "DCF_TEST_估值模型.xlsx")
    monkeypatch.setattr(settings, "excel_model_root", str(tmp_path))
    monkeypatch.setattr(excel, "_CACHE", {})
    model = excel.load_model("TEST")
    assert model["available"], model.get("error")
    a_ = model["assumptions"]
    assert (a_["wacc"], a_["terminal_growth"], a_["shares_100m"], a_["model_current_price"]) == (0.09, 0.02, 10.0, 50.0)
    assert a_["ebit_margin"] == pytest.approx(0.4) and model["unit_scale"] == 1e8
    assert model["historical"]["non_operating_expense_100m"] == -2.0
