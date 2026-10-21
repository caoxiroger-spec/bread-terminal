"""Verify the downloaded release snapshot against the live calculation result."""
import json
from pathlib import Path

from openpyxl import load_workbook


root = Path(__file__).resolve().parents[1] / "artifacts" / "functional-audit"
report = json.loads((root / "production-results.json").read_text(encoding="utf-8"))
export = report["export"]
workbook = load_workbook(export["downloaded_file"], data_only=False, read_only=True)


def value_for(sheet, label):
    for row in workbook[sheet].iter_rows(values_only=True):
        if len(row) > 2 and row[1] == label:
            return row[2]
    raise AssertionError(f"Missing {sheet}: {label}")


try:
    assert len(workbook.sheetnames) == 13
    assert "Stock News" in workbook.sheetnames
    intrinsic = value_for("Summary", "内在价值/股")
    wacc = value_for("Assumptions", "wacc")
    assert abs(intrinsic - export["expected_intrinsic"]) < 1e-8
    assert wacc == export["expected_wacc"]
    news_rows = list(workbook["Stock News"].iter_rows(values_only=True))
    links = [cell for row in news_rows for cell in row if isinstance(cell, str) and cell.startswith("https://")]
    assert links, "No actual source URLs exported"
    formulas = sum(cell.data_type == "f" for sheet in workbook for row in sheet for cell in row)
    result = {"passed": True, "sheets": workbook.sheetnames, "intrinsic": intrinsic, "wacc": wacc,
              "news_links": len(links), "formula_cells": formulas, "kind": "calculation_snapshot",
              "native_excel_recalculation": False}
    (root / "export-verification.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result))
finally:
    workbook.close()
