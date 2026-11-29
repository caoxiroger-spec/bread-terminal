"""Offline tests for assumption suggestions, guidance extraction, and Forward P/E."""
from __future__ import annotations

import threading
from copy import deepcopy

import pytest
from openpyxl import Workbook
from sqlalchemy import create_engine

from app.config import settings
from app.services import excel_model_service as excel
from app.services import workbook_workspace as workspace
from app.services import assumption_suggestions as suggestions
from app.services import guidance_extract, macro_rates, forward_pe

NVDA_PR = (
    "NVIDIA issued the following guidance for the third quarter of fiscal 2026. "
    "Revenue is expected to be $108.0 billion, plus or minus 2%. "
    "GAAP and non-GAAP gross margins are expected to be 74.0%, plus or minus 50 basis points. "
    "GAAP and non-GAAP operating expenses are expected to be approximately $9.2 billion and $9.0 billion, respectively. "
    "For fiscal 2026, we expect our full-year GAAP and non-GAAP tax rates to be 16.5%, plus or minus 1%, except for any discrete items."
)
AAPL_PR = (
    "The Company will provide live and archived audio webcasts of the conference call, "
    "during which management will discuss the September quarter results and business outlook. "
    "Apple continues to invest in new products and services."
)
GOOG_PR = (
    "Alphabet today announced financial results for the quarter. "
    "Sundar Pichai said the company had a strong quarter, and that Gemini and AI overviews "
    "are seeing great momentum, without providing numerical forward guidance."
)
FOMC_CUT = (
    "The Committee decided to lower the target range for the federal funds rate by 1/4 percentage point "
    "to 3-3/4 to 4 percent. Voting for this action were all members except Ms. Bowman. "
    "Ms. Bowman dissented because she preferred to lower the target range by 1/2 percentage point to 3-1/2 to 3-3/4 percent."
)
FRED_10Y = "DATE,DGS10\n2026-10-20,4.69\n2026-10-23,.\n2026-10-24,4.96\n"
FRED_UPPER = "DATE,DFEDTARU\n2026-10-24,4.00\n"
FRED_LOWER = "DATE,DFEDTARL\n2026-10-24,3.75\n"
FOMC_RSS = """<?xml version="1.0"?>
<rss version="2.0"><channel>
<title>Federal Reserve Board Press Releases</title>
<item>
  <title>Federal Reserve issues FOMC statement</title>
  <link>https://www.federalreserve.gov/newsevents/pressreleases/monetary20261029a.htm</link>
  <pubDate>Wed, 29 Oct 2026 18:00:00 GMT</pubDate>
  <description>{desc}</description>
</item>
</channel></rss>
""".format(desc=FOMC_CUT.replace("&", "&amp;"))


def _labeled_workbook(path, *, currency="USD", rf=0.0469, duplicates=False, wacc_formula=True, extra_rf=False):
    wb = Workbook()
    summary = wb.active
    summary.title = "估值摘要"
    summary["A2"] = f"币种: {currency}"
    assumptions = wb.create_sheet("估值假设")
    rows = [
        ("无风险利率", rf, "0.00%"),
        ("税前债务成本", 0.055, "0.00%"),
        ("债务权重", 0.10, "0.00%"),
        ("FY+1 收入增长率", 0.20, "0.00%"),
        ("毛利率", 0.70, "0.00%"),
        ("有效税率", 0.15, "0.00%"),
        ("稀释股本", 24500000000, "0"),
    ]
    for index, (label, value, number_format) in enumerate(rows, start=5):
        assumptions[f"A{index}"] = label
        assumptions[f"B{index}"] = value
        assumptions[f"B{index}"].number_format = number_format
    assumptions["A12"] = "WACC"
    if wacc_formula:
        assumptions["B12"] = "=B5+B6*B7"
    else:
        assumptions["B12"] = 0.09
    if extra_rf:
        assumptions["A20"] = "无风险利率"
        assumptions["B20"] = 0.05
    income = wb.create_sheet("利润表")
    income["A3"] = "财年"
    income["B3"] = 2025
    income["C3"] = 2026
    income["A4"] = "营业收入"
    income["B4"] = 1300  # already in model units; tests stub unit_scale=1e8 => 1.3e11
    income["C4"] = "=B4*(1+估值假设!B8)"
    income["A5"] = "基本EPS"
    income["B5"] = 4.0
    income["C5"] = 5.5
    if duplicates:
        assumptions["A21"] = "毛利率（备选）"  # should not match ^毛利率 exactly? It does not start as 毛利率 only if we use ^毛利率$
        # Force a second exact ^毛利率 hit:
        assumptions["A22"] = "毛利率"
        assumptions["B22"] = 0.71
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    wb.close()
    return path


@pytest.fixture
def env(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'suggestions.db'}")
    root = tmp_path / "models"
    path = _labeled_workbook(root / "NVDA" / "DCF_NVDA_估值模型.xlsx")
    monkeypatch.setattr(workspace, "engine", engine)
    monkeypatch.setattr(workspace, "MODEL_STORAGE", tmp_path / "storage")
    monkeypatch.setattr(settings, "excel_model_root", str(root))
    monkeypatch.setattr(settings, "excel_model_enabled", True)
    monkeypatch.setattr(excel, "_CACHE", {})
    workspace._templates.clear()
    workspace._ready.clear()
    suggestions._busy.clear()
    macro_rates._cache.clear()
    monkeypatch.setattr(suggestions, "catalog_info", lambda ticker: {"ticker": ticker, "currency": "USD", "unit_scale": 1e8})
    import app.services.filing_facts as filing_facts
    monkeypatch.setattr(filing_facts, "get_facts", lambda *args, **kwargs: {"data_available": False, "rows": [], "error": "offline"})
    yield {"engine": engine, "path": path, "root": root}
    engine.dispose()


def _fake_fetch(url, timeout=10.0):
    if "DGS10" in url:
        return FRED_10Y
    if "DFEDTARU" in url:
        return FRED_UPPER
    if "DFEDTARL" in url:
        return FRED_LOWER
    if "press_monetary" in url or "federalreserve" in url and url.endswith(".xml"):
        return FOMC_RSS
    if "federalreserve.gov" in url:
        return f"<html><p>{FOMC_CUT}</p></html>"
    raise AssertionError(f"unexpected fetch: {url}")


@pytest.fixture
def offline_macro(monkeypatch):
    monkeypatch.setattr(macro_rates, "fetch", _fake_fetch)
    macro_rates._cache.clear()


# --- extraction ---

def test_nvda_press_release_extracts_revenue_band_and_margin_bps():
    facts = guidance_extract.extract(NVDA_PR, "https://nvidianews.nvidia.com/example")
    by = {fact["metric"]: fact for fact in facts}
    assert by["revenue"]["mid"] == pytest.approx(108e9)
    assert by["revenue"]["low"] == pytest.approx(108e9 * 0.98)
    assert by["revenue"]["high"] == pytest.approx(108e9 * 1.02)
    assert by["gross_margin"]["mid"] == pytest.approx(0.74)
    assert by["gross_margin"]["low"] == pytest.approx(0.735)
    assert by["gross_margin"]["high"] == pytest.approx(0.745)
    assert by["operating_expenses"]["mid"] == pytest.approx(9.2e9)
    assert by["tax_rate"]["period"] == "fiscal_year"
    assert by["tax_rate"]["mid"] == pytest.approx(0.165)
    assert by["tax_rate"]["low"] == pytest.approx(0.155)
    assert by["tax_rate"]["high"] == pytest.approx(0.175)


def test_apple_and_google_press_releases_have_no_numeric_guidance():
    assert guidance_extract.extract(AAPL_PR) == []
    assert guidance_extract.extract(GOOG_PR) == []


def test_revenue_runrate_states_reported_guided_and_extrapolated():
    result = guidance_extract.revenue_runrate_growth(
        base_revenue=100e9,
        reported_quarters=[{"end": "2025-04-27", "amount": 40e9, "source": "reported"},
                           {"end": "2025-07-27", "amount": 44e9, "source": "reported"}],
        guidance={"mid": 108e9, "period_label": "Q3 FY2026"},
    )
    assert result["gap"] is None
    assert result["coverage"]["reported"] == 2
    assert result["coverage"]["guided"] == 1
    assert result["coverage"]["extrapolated"] == 1
    assert result["coverage"]["fy_revenue"] == pytest.approx(40e9 + 44e9 + 108e9 + 108e9)
    assert result["value"] == pytest.approx((40 + 44 + 108 + 108) / 100 - 1)


def test_gross_margin_skips_when_already_inside_range():
    fact = {"low": 0.735, "mid": 0.74, "high": 0.745}
    assert guidance_extract.gross_margin_target(0.74, fact)["value"] is None
    assert guidance_extract.gross_margin_target(0.70, fact)["value"] == pytest.approx(0.735)
    assert guidance_extract.gross_margin_target(0.80, fact)["value"] == pytest.approx(0.745)


# --- FOMC / macro ---

def test_fomc_parser_ignores_dissent_sentence():
    decision = macro_rates.extract_committee_decision(FOMC_CUT)
    assert decision["action"] == "cut"
    assert decision["lower_percent"] == pytest.approx(3.75)
    assert decision["upper_percent"] == pytest.approx(4.0)
    assert "Bowman" not in decision["excerpt"]
    assert "3-1/2" not in decision["excerpt"]


def test_macro_threshold_and_grouping(offline_macro):
    rates = macro_rates.get_rates("USD")
    assert rates["ust10y"]["percent"] == pytest.approx(4.96)
    events = macro_rates.get_events()
    cards = macro_rates.macro_suggestions(
        rf=0.0469, kd=0.055, debt_weight=0.10, currency="USD", rates=rates, events=events
    )
    rf = next(card for card in cards if card["cell_key_name"] == "rf")
    kd = next(card for card in cards if card["cell_key_name"] == "kd")
    assert rf["after"] == pytest.approx(0.0496)
    assert kd["after"] == pytest.approx(0.055 + (0.0496 - 0.0469))
    assert rf["group_id"] == kd["group_id"]
    # 5bp-equivalent or tiny moves do not produce a target
    tight = macro_rates.macro_suggestions(
        rf=0.0496, kd=0.055, debt_weight=0.10, currency="USD", rates=rates, events=events
    )
    assert not [card for card in tight if card.get("after") is not None]
    # User rule: 10bp is enough to suggest; 9bp is not.
    below = macro_rates.macro_suggestions(
        rf=0.0487, kd=0.055, debt_weight=0.10, currency="USD", rates=rates, events=events
    )
    assert not [card for card in below if card.get("cell_key_name") == "rf" and card.get("after") is not None]
    at_threshold = macro_rates.macro_suggestions(
        rf=0.0486, kd=0.055, debt_weight=0.10, currency="USD", rates=rates, events=events
    )
    rf10 = next(card for card in at_threshold if card["cell_key_name"] == "rf")
    assert rf10["after"] == pytest.approx(0.0496)
    assert "阈值 10bp" in rf10["formula"]
    # Live-like 23bp gap (4.92% vs 4.69%) must also suggest.
    live_like = {**rates, "ust10y": {**(rates["ust10y"] or {}), "percent": 4.92, "value": 0.0492}}
    mid = macro_rates.macro_suggestions(
        rf=0.0469, kd=0.05, debt_weight=0.08, currency="USD", rates=live_like, events=events
    )
    rf23 = next(card for card in mid if card["cell_key_name"] == "rf")
    assert rf23["after"] == pytest.approx(0.0492)
    assert "23bp" in rf23["formula"]


def test_cny_model_does_not_use_ust(offline_macro, monkeypatch):
    monkeypatch.setattr(macro_rates, "china_10y", lambda: None)
    cards = macro_rates.macro_suggestions(rf=0.02, kd=0.03, debt_weight=0.1, currency="CNY")
    assert cards and cards[0]["gap"] and "美债" in cards[0]["gap"]


# --- locate / lifecycle ---

def test_locate_unique_missing_multiple_and_formula(env, tmp_path, monkeypatch):
    source = workspace.template("NVDA")
    assert suggestions.locate(source, "rf")["ok"]
    assert suggestions.locate(source, "rf")["cell"]["key"].endswith("B5")
    wacc = suggestions.locate(source, "wacc", writable=True)
    assert not wacc["ok"] and "公式" in wacc["gap"]
    debt = suggestions.locate(source, "debt_weight", writable=True)
    assert not debt["ok"] and "展示" in debt["gap"]
    # missing
    source_missing = {"roles": source["roles"], "sheets": source["sheets"], "cells": {key: cell for key, cell in source["cells"].items() if cell.get("label") != "无风险利率"}}
    assert "未找到" in suggestions.locate(source_missing, "rf")["gap"]
    # multiple
    other = _labeled_workbook(env["root"] / "DUP" / "DCF_DUP_估值模型.xlsx", extra_rf=True)
    monkeypatch.setattr(excel, "_CACHE", {})
    workspace._templates.clear()
    # Use a temporary ticker folder
    import shutil
    # already saved as DUP
    dup = workspace.template("DUP")
    found = suggestions.locate(dup, "rf")
    assert not found["ok"] and "多处" in found["gap"]


def test_producers_never_call_save_document(env, offline_macro, monkeypatch):
    monkeypatch.setattr(guidance_extract, "official_documents", lambda ticker, documents=None: [
        {"title": "NVIDIA Announces Financial Results", "url": "https://nvidianews.nvidia.com/example",
         "filed": "2026-08-27", "text": NVDA_PR}
    ])
    monkeypatch.setattr(guidance_extract, "quarterly_reported_revenues", lambda rows, fy_end: [
        {"end": "2025-04-27", "amount": 44e9, "source": "reported"},
        {"end": "2025-07-27", "amount": 46e9, "source": "reported"},
    ])

    def boom(*args, **kwargs):
        raise AssertionError("save_document must not be called")

    monkeypatch.setattr(workspace, "save_document", boom)
    result = suggestions.refresh("NVDA", ai=False, force=True)
    assert result["ticker"] == "NVDA"
    assert workspace.get_document("NVDA")["revision"] == 0
    assert any(item["producer"] == "macro.ust10y" for item in result["items"])
    growth = next(item for item in result["items"] if item.get("cell_key_name") == "growth_fy1")
    margin = next(item for item in result["items"] if item.get("cell_key_name") == "gross_margin")
    assert growth["after"] is not None
    assert margin["after"] == pytest.approx(0.735)
    assert "50" in (margin["evidence"]["fact"]["excerpt"] + (margin.get("formula") or "")) or margin["evidence"]["fact"]["low"] == pytest.approx(0.735)


def test_dismiss_restore_and_applied_after_saved_revision(env, offline_macro, monkeypatch):
    monkeypatch.setattr(guidance_extract, "official_documents", lambda ticker, documents=None: [
        {"title": "PR", "url": "https://example.com/nvda", "filed": "2026-08-27", "text": NVDA_PR}
    ])
    result = suggestions.refresh("NVDA", force=True)
    rf = next(item for item in result["items"] if item.get("cell_key_name") == "rf" and item["status"] == "new")
    suggestions.dismiss("NVDA", rf["suggestion_id"], "暂时不用")
    listed = suggestions.list_suggestions("NVDA")
    assert next(item for item in listed["items"] if item["suggestion_id"] == rf["suggestion_id"])["status"] == "dismissed"
    suggestions.restore("NVDA", rf["suggestion_id"])
    listed = suggestions.list_suggestions("NVDA")
    assert next(item for item in listed["items"] if item["suggestion_id"] == rf["suggestion_id"])["status"] == "new"
    # Apply via a saved revision, not by the producer
    cases = {"bear": {}, "base": {rf["cell_key"]: {"value": rf["after"], "reason": "宏观建议", "suggestion_id": rf["suggestion_id"]}}, "bull": {}}
    workspace.save_document("NVDA", 0, cases, message="采纳无风险利率建议")
    listed = suggestions.list_suggestions("NVDA")
    assert next(item for item in listed["items"] if item["suggestion_id"] == rf["suggestion_id"])["status"] == "applied"


def test_refresh_conflict_returns_busy(env, offline_macro, monkeypatch):
    monkeypatch.setattr(guidance_extract, "official_documents", lambda *args, **kwargs: [])
    suggestions._busy.add("NVDA")
    with pytest.raises(workspace.Conflict, match="扫描"):
        suggestions.refresh("NVDA")
    suggestions._busy.discard("NVDA")


def test_no_numeric_guidance_only_leaves_gaps(env, offline_macro, monkeypatch):
    monkeypatch.setattr(guidance_extract, "official_documents", lambda ticker, documents=None: [
        {"title": "Apple earnings", "url": "https://apple.com/pr", "filed": "2026-10-30", "text": AAPL_PR}
    ])
    result = suggestions.refresh("NVDA", force=True)
    growth = next(item for item in result["items"] if item.get("cell_key_name") == "growth_fy1")
    assert growth["after"] is None and growth["gap"]


def test_llm_extract_rejects_unquoted_or_extra_fields():
    text = NVDA_PR
    def run(_text):
        return {"facts": [
            {"metric": "revenue", "mid": 108e9, "excerpt": "Revenue is expected to be $108.0 billion, plus or minus 2%.", "period": "next_quarter"},
            {"metric": "revenue", "mid": 200e9, "excerpt": "Revenue is expected to be $108.0 billion, plus or minus 2%."},
            {"metric": "eps", "mid": 1.0, "excerpt": "not in the document"},
            {"metric": "tax_rate", "mid": 0.165, "excerpt": "tax rates to be 16.5%, plus or minus 1%", "extra": "nope"},
        ]}
    result = guidance_extract.optional_llm_extract(text, True, run)
    assert result["ai"]["available"] is True
    assert len(result["facts"]) == 1
    assert result["facts"][0]["mid"] == 108e9
    disabled = guidance_extract.optional_llm_extract(text, False, run)
    assert disabled == {"ai": {"available": False}, "facts": []}


# --- Forward P/E ---

def test_forward_pe_priority_and_guards(env, monkeypatch):
    monkeypatch.setattr(forward_pe, "_valid_price", lambda ticker, currency: {
        "ok": True, "price": 180.0, "currency": "USD", "market": {"price": 180.0}
    })
    facts = {
        "facts": guidance_extract.extract(NVDA_PR + " Diluted EPS is expected to be $6.50 for fiscal 2026.")
    }
    # Management EPS wins
    result = forward_pe.compute("NVDA", facts=facts, estimates={"data_available": True, "eps_fy1": 5.0})
    assert result["selected"] == "management_eps"
    assert result["forward_pe"] == pytest.approx(180 / 6.50)
    # No management EPS -> derived
    facts_no_eps = {"facts": [fact for fact in guidance_extract.extract(NVDA_PR) if fact["metric"] != "eps"]}
    result = forward_pe.compute("NVDA", facts=facts_no_eps, estimates={"data_available": True, "eps_fy1": 5.0})
    assert result["selected"] == "derived_eps"
    assert result["forward_pe"] is not None
    # Derived unavailable -> consensus
    result = forward_pe.compute("NVDA", facts={"facts": []}, estimates={"data_available": True, "eps_fy1": 5.0})
    assert result["selected"] == "consensus_eps"
    assert result["forward_pe"] == pytest.approx(180 / 5.0)
    # Consensus unavailable -> workbook FY+1 基本EPS (C5 = 5.5)
    result = forward_pe.compute("NVDA", facts={"facts": []}, estimates={"data_available": False})
    assert result["selected"] == "workbook_eps"
    assert result["forward_pe"] == pytest.approx(180 / 5.5)
    # Negative management EPS is skipped; with no other tiers, no P/E is published.
    monkeypatch.setattr(forward_pe, "_locate_eps", lambda *args, **kwargs: {"ok": False, "gap": "数据不可用：利润表未找到「基本EPS」"})
    result = forward_pe.compute("NVDA", facts={"facts": [{"metric": "eps", "period": "fiscal_year", "mid": -1.0, "currency": "USD"}]}, estimates={})
    mgmt = next(tier for tier in result["tiers"] if tier["name"] == "management_eps")
    assert mgmt["eps"] is None
    assert "负" in (mgmt["gap"] or "")
    assert result["forward_pe"] is None
    assert "负" in (result["reason"] or "") or "数据不可用" in (result["reason"] or "")
    # Currency mismatch
    result = forward_pe.compute("NVDA", facts={"facts": [{"metric": "eps", "period": "fiscal_year", "mid": 6.5, "currency": "CNY"}]}, estimates={})
    assert result["forward_pe"] is None
    assert "币种" in result["reason"]
    # Untrusted price
    monkeypatch.setattr(forward_pe, "_valid_price", lambda ticker, currency: {
        "ok": False, "gap": "数据不可用：现价不可信，未计算 Forward P/E", "market": {}
    })
    result = forward_pe.compute("NVDA", facts=facts, estimates={"eps_fy1": 5.0})
    assert result["forward_pe"] is None
    assert "现价" in result["reason"]
