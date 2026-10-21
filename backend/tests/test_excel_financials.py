from __future__ import annotations

import hashlib
import os
from contextlib import closing
from types import SimpleNamespace
from unittest.mock import Mock
from zipfile import ZipFile, ZIP_DEFLATED
from xml.etree import ElementTree

import pytest
from openpyxl import Workbook, load_workbook

from app.services import company_service, excel_financials_service as excel

INCOME = "\u5229\u6da6\u8868"
BALANCE = "\u8d44\u4ea7\u8d1f\u503a\u8868"
CASHFLOW = "\u73b0\u91d1\u6d41\u91cf\u8868"
REVENUE = "\u8425\u4e1a\u6536\u5165"


@pytest.fixture
def history_workbooks(tmp_path, monkeypatch):
    paths = {}
    for ticker in ("NVDA", "PDD", "BRK.B"):
        wb = Workbook()
        wb.active.title = "Summary"
        unit = "\u4ebf\u4eba\u6c11\u5e01" if ticker == "PDD" else "\u4ebf\u7f8e\u5143"
        for name in (INCOME, BALANCE, CASHFLOW):
            ws = wb.create_sheet(name)
            ws["A1"] = f"{ticker} {name} (\u5355\u4f4d\uff1a{unit})"
            periods = ("FY25", "FY26", "FY27E") if ticker == "NVDA" else ("2024", "2025", "2026E")
            ws.append([])
            for col, value in enumerate(("\u8d22\u5e74", *periods), 1):
                ws.cell(3, col, value)
            ws["A4"], ws["B4"], ws["C4"], ws["D4"] = REVENUE, 100.25, 120.5, 9999
            ws["A5"], ws["B5"], ws["C5"], ws["D5"] = "Missing cached formula", "=B4*2", "=C4*2", "=D4*2"
            ws["A6"], ws["B6"], ws["C6"] = "Missing input", None, 0
            ws["A7"], ws["B7"], ws["C7"] = "Margin", 0.25, 0.3
            ws["B7"].number_format = ws["C7"].number_format = "0.0%"
            ws["A8"], ws["B8"], ws["C8"] = "Basic EPS", 2.5, 3
            ws["A9"] = "\u6ce8: source text is not a financial metric"
        path = tmp_path / f"DCF_{ticker}.xlsx"
        wb.save(path)
        wb.close()
        paths[ticker] = path

    def model(ticker):
        if ticker not in paths:
            return None
        return {"workbook_path": str(paths[ticker]), "currency": "CNY" if ticker == "PDD" else "USD", "available": False}

    monkeypatch.setattr(excel, "load_model", model)
    monkeypatch.setattr(excel, "_CACHE", {})
    return paths


@pytest.mark.parametrize("ticker,currency,years", [("NVDA", "USD", [2025, 2026]), ("PDD", "CNY", [2024, 2025]), ("BRK.B", "USD", [2024, 2025])])
def test_reads_real_history_without_forecasts_or_zero_fabrication(history_workbooks, ticker, currency, years):
    path = history_workbooks[ticker]
    before = hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_mtime_ns
    result = excel.load_financials(ticker)
    assert result["data_available"] is True
    assert result["currency"] == currency
    assert result["is_demo"] is False
    for statement, records in result["data"].items():
        assert [r["fiscal_year"] for r in records] == years
        assert all(r["is_actual"] for r in records)
        assert records[0][REVENUE] == 100.25
        assert records[1][REVENUE] == 120.5
        assert records[0]["Missing cached formula"] is None
        assert records[0]["Missing input"] is None
        assert records[1]["Missing input"] == 0
        assert len(records) == 2
        meta = result["source"]["statements"][statement]
        assert len(meta["excluded_forecast_periods"]) == 1
        assert meta["field_units"]["Margin"] == "percent"
        assert meta["field_units"]["Basic EPS"] == f"{currency}/share"
        assert meta["missing_formula_cells"][records[0]["period"]]["Missing cached formula"] == "B5"
    assert result["source"]["provider"] == "excel_workbook"
    assert result["source"]["is_live"] is False
    assert result["source"]["independently_verified"] is False
    assert result["last_updated"] == result["source"]["last_modified"]
    assert result["source"]["workbook_mtime_ns"] == before[1]
    assert (hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_mtime_ns) == before


def test_cache_uses_mtime_and_returns_independent_objects(history_workbooks, monkeypatch):
    reader = Mock(wraps=excel.load_workbook)
    monkeypatch.setattr(excel, "load_workbook", reader)
    first = excel.load_financials("NVDA")
    first["data"]["income"][0][REVENUE] = -1
    assert excel.load_financials("NVDA")["data"]["income"][0][REVENUE] == 100.25
    assert reader.call_count == 2
    assert all(call.kwargs["read_only"] for call in reader.call_args_list)
    path = history_workbooks["NVDA"]
    stamp = path.stat()
    with closing(load_workbook(path)) as wb:
        wb[INCOME]["B4"] = 777
        wb.save(path)
    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns + 2_000_000_000))
    assert excel.load_financials("NVDA")["data"]["income"][0][REVENUE] == 777
    assert reader.call_count == 4


def test_brk_aliases_resolve_the_same_workbook(history_workbooks):
    for ticker in ("BRK", "BRK-B", "BRK_B", "brk.b"):
        assert excel.load_financials(ticker)["ticker"] == "BRK.B"


def test_saved_formula_cache_is_used_but_error_and_missing_caches_remain_null(history_workbooks):
    path = history_workbooks["NVDA"]
    # openpyxl does not calculate; add a saved numeric cache to the test fixture XML.
    with ZipFile(path) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    namespace = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    tree = ElementTree.fromstring(parts["xl/worksheets/sheet2.xml"])
    tree.find(".//s:c[@r='B5']/s:v", namespace).text = "200.5"
    error = tree.find(".//s:c[@r='C5']", namespace)
    error.set("t", "e")
    error.find("s:v", namespace).text = "#VALUE!"
    parts["xl/worksheets/sheet2.xml"] = ElementTree.tostring(tree)
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        for name, data in parts.items():
            archive.writestr(name, data)
    result = excel.load_financials("NVDA")
    assert result["data"]["income"][0]["Missing cached formula"] == 200.5
    assert result["data"]["income"][1]["Missing cached formula"] is None


def test_financials_service_prefers_workbook_over_provider_and_old_cache(history_workbooks, monkeypatch):
    provider = Mock(side_effect=AssertionError("provider must not run"))
    monkeypatch.setattr(company_service, "get_financial_provider", provider)
    monkeypatch.setattr(company_service.cache, "get", Mock(return_value={"data_available": True, "data": {}}))
    result = company_service.get_financials("PDD")
    assert result["currency"] == "CNY"
    assert result["source"]["provider"] == "excel_workbook"
    company_service.cache.get.assert_not_called()
    provider.assert_not_called()


@pytest.mark.parametrize("data", [{}, {"income": [], "balance": [], "cashflow": []}, {"income": [{"period": "2025", "fiscal_year": 2025, "revenue": None}]}])
def test_yahoo_empty_statements_are_unavailable_not_demo(data, monkeypatch):
    monkeypatch.setattr(excel, "load_financials", lambda *args, **kwargs: None)
    monkeypatch.setattr(company_service, "get_financial_provider", lambda: SimpleNamespace(name="yahoo", get_financials=lambda _: {"data": data}))
    monkeypatch.setattr(company_service.cache, "set", Mock())
    result = company_service.get_financials("NVDA", force_refresh=True)
    assert result["data_available"] is False
    assert result["data"] == {}
    assert "no usable financial statements" in result["error"]
    assert company_service.cache.set.call_args.args[2] == 60


def test_api_exposes_three_statement_rows_and_their_provenance(history_workbooks, monkeypatch):
    from app.api.company import get_financials
    monkeypatch.setattr(company_service, "get_financial_provider", Mock(side_effect=AssertionError("no network")))
    rows = get_financials("NVDA", refresh=False)
    assert len(rows) == 6
    assert {row.statement_type for row in rows} == {"income", "balance", "cashflow"}
    assert all(row.source["workbook_mtime_ns"] for row in rows)
    assert all(row.is_actual for row in rows)
    assert all(row.currency == "USD" for row in rows)
