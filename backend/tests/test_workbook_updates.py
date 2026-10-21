from copy import deepcopy
import io
from openpyxl import load_workbook
import pytest
from sqlalchemy import create_engine
from app.services import workbook_workspace as workspace, filing_sync, management_briefing


@pytest.fixture
def original(tmp_path, monkeypatch, real_workbooks):
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setattr(workspace, "engine", engine)
    monkeypatch.setattr(workspace, "MODEL_STORAGE", tmp_path / "models")
    source = workspace.template("NVDA")
    yield source
    engine.dispose()


def fact(metric="营业收入", value=12300000000, period_type="annual", unit="USD", end="2025-01-26"):
    return dict(metric=metric, value=value, period_type=period_type, start="2024-01-29", end=end, unit=unit, filed="2025-02-20", form="10-K", tag="Revenues", accession="0000000001-25-000001", url="https://www.sec.gov/example")


def test_filing_sync_never_maps_quarters_or_other_currency(original):
    document = workspace.get_document("NVDA")
    facts = [fact(), fact(value=900, period_type="quarter"), fact(value=800, unit="CNY")]
    rows, _ = filing_sync.proposals(original, document, facts)
    row = next(row for row in rows if row["key"] == "利润表!E4")
    assert row["proposed"] == 123
    document["cases"]["bull"][row["key"]] = {"value": 100, "source": "manual"}
    assert next(row for row in filing_sync.proposals(original, document, facts)[0] if row["key"] == "利润表!E4")["manual_conflict"]


def test_capex_sign_and_actual_balance_alias_match_original(original):
    document = workspace.get_document("NVDA")
    facts = [fact(end="2022-01-30"), fact(metric="资本支出", value=976000000, end="2022-01-30"), fact(metric="资产总计", value=44187000000, period_type="instant", end="2022-01-30")]
    rows, _ = filing_sync.proposals(original, document, facts)
    capex = next(row for row in rows if row["key"] == "现金流量表!B8")
    assert capex["proposed"] == -9.76
    assert capex["sign_conversion"] == -1
    assert not capex["changed"]
    assert next(row for row in rows if row["key"] == "资产负债表!B29")["proposed"] == 441.87


def test_filing_sync_saved_audit_and_automatic_mapping(original, monkeypatch):
    monkeypatch.setattr(filing_sync.filing_facts, "get_facts", lambda *args: {"data_available": True, "rows": [fact()]})
    result = filing_sync.synchronize("NVDA", 0, ["利润表!E4"])
    assert result["revision"] == 1
    assert all(result["document"]["cases"][case]["利润表!E4"]["value"] == 123 for case in workspace.CASES)
    assert workspace.revisions("NVDA")[0]["message"].startswith("SEC")
    filing_sync.set_configuration("NVDA", True, ["利润表!E4"])
    filing_sync.auto_sync("NVDA")
    assert workspace.get_document("NVDA")["revision"] == 1


def test_new_stock_clears_financial_inputs_and_preserves_formulas(original):
    doc = workspace.create_from_template("TESTNEW", "NVDA", "Test New Company")
    source = workspace.template("TESTNEW")
    assert source["cells"]["利润表!B4"]["raw"] == ""
    assert source["cells"]["利润表!B4"]["editable"]
    for key, cell in original["cells"].items():
        if cell["formula"]:
            assert source["cells"][key]["formula"] == cell["formula"]
    result = workspace.calculate("TESTNEW", doc["cases"])
    assert not result["cases"]["base"]["valid"]
    assert result["cases"]["base"]["metrics"]["intrinsic"] is None
    assert "利润表!B4" in result["cases"]["base"]["missing_inputs"]
    assert any(row["ticker"] == "TESTNEW" for row in workspace.list_models())
    with pytest.raises(workspace.Conflict): workspace.create_from_template("TESTNEW", "NVDA", "Other")
    content, name = workspace.export_original("TESTNEW", "base", 0, True)
    assert "INCOMPLETE" in name
    assert load_workbook(io.BytesIO(content), data_only=True).worksheets[0]["B6"].value is None
    cases = {case: {key: {"value": original["cells"][key]["raw"], "reason": "Test data only"} for key in doc["required_cells"]} for case in workspace.CASES}
    workspace.save_document("TESTNEW", 0, cases)
    result = workspace.calculate("TESTNEW", cases)
    assert result["cases"]["base"]["valid"]
    assert result["cases"]["base"]["metrics"]["intrinsic"] == pytest.approx(workspace.calculate("NVDA")["cases"]["base"]["metrics"]["intrinsic"])
    content, name = workspace.export_original("TESTNEW", "base", 1)
    assert "INCOMPLETE" not in name
    exported = load_workbook(io.BytesIO(content), data_only=True)
    assert exported.worksheets[0]["B6"].value == pytest.approx(result["cases"]["base"]["metrics"]["intrinsic"])


def test_explicit_source_acceptance_requires_matching_fingerprint(original, monkeypatch):
    cases = {case: {} for case in workspace.CASES}
    cases["base"]["利润表!B4"] = {"value": 300}
    workspace.save_document("NVDA", 0, cases)
    changed = {**original, "cells": deepcopy(original["cells"]), "fingerprint": "changed-fingerprint"}
    changed["cells"]["利润表!B4"]["raw"] = 290
    monkeypatch.setattr(workspace, "template", lambda ticker: changed)
    with pytest.raises(workspace.Conflict): workspace.save_document("NVDA", 1, cases)
    with pytest.raises(workspace.Conflict): workspace.save_document("NVDA", 1, cases, "", True, "old")
    workspace.save_document("NVDA", 1, cases, "Checked", True, "changed-fingerprint")
    assert workspace.get_document("NVDA")["source_conflicts"] == []


def test_news_review_deduplicates_and_rejects_undated_future_naive(original, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from app.services import workbook_news_monitor as monitor
    now = datetime.now(timezone.utc)
    def article(id, date):
        return {"id": id, "importance": "high", "published_at": date, "title": id, "url": "https://example.com/article"}
    items = [article("recent", now.isoformat()), article("future", (now + timedelta(days=1)).isoformat()), article("old", (now - timedelta(days=3)).isoformat()), article("naive", now.replace(tzinfo=None).isoformat())]
    monkeypatch.setattr(monitor.stock_news_service, "get_stock_news", lambda *args, **kw: {"articles": items})
    monitor.scan("NVDA"); monitor.scan("NVDA")
    assert len(monitor.recent()) == 1
    assert monitor.recent()[0]["title"] == "recent"


def test_management_reads_body_date_and_distinguishes_notice():
    raw = b'<div class="article"><h1>Company Announces Financial Results</h1><p>August 26, 2026</p><p>Company reported revenue of $96.2 billion.</p><p>Outlook</p><p>Revenue is expected to be $108.0 billion, plus or minus 2%.</p></div>'
    result = management_briefing.summarize_html(raw, "https://example.com/results")
    assert result["date"] == "2026-08-26"
    assert "108.0" in result["key_points"][1]
    assert len(result["excerpt"].split()) <= 24
    notice = raw.replace(b"Company Announces Financial Results", b"Company Sets Conference Call for Financial Results")
    assert management_briefing.summarize_html(notice, "https://example.com/call")["kind"] == "event_notice"
    with pytest.raises(ValueError): management_briefing.fetch_public("https://127.0.0.1/private", {"example.com"})


def test_management_skips_generic_heading_and_handles_rmb():
    raw = '<h1>News Release</h1><h1>PDD Holdings Announces Second Quarter Financial Results</h1><main><p>August 24, 2026</p><p>Total revenues in the quarter were RMB112.4 billion.</p></main>'
    article = management_briefing.summarize_html(raw, "https://example.com/release")
    assert article["title"].startswith("PDD Holdings")
    assert "112.4" in article["key_points"][0]
    assert "人民币" in article["key_points"][0]
    notice = '<h1>Company to Report Financial Results on August 24, 2026</h1><main>August 17, 2026<p>Upcoming conference.</p></main>'
    assert management_briefing.summarize_html(notice, "https://example.com")["date"] == "2026-08-17"
    licensing = '<h1>ARM Conference Call Transcript</h1><p>August 17, 2026</p><p>Royalty revenue reached a record $620 million.</p>'
    assert not any("已披露收入" in text for text in management_briefing.summarize_html(licensing, "https://example.com")["key_points"])
