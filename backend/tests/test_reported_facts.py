from app.services.reported_facts import extract_reported_facts


def test_release_facts_keep_currencies_and_quarter_period():
    text = "Company announced consolidated revenue of NT$1,270.38 billion, net income of NT$706.56 billion for the second quarter ended June 30, 2026. In US dollars, second quarter revenue was $40.20 billion."
    rows = extract_reported_facts(text, "https://www.sec.gov/release", "2026-07-16")
    assert len(rows) == 3
    assert next(row for row in rows if row["unit"] == "USD")["value"] == 40200000000
    assert next(row for row in rows if row["metric"] == "营业收入" and row["unit"] == "TWD")["value"] == 1270380000000
    assert all(row["start"] is None and row["end"] == "2026-06-30" and row["period_type"] == "quarter" for row in rows)


def test_release_without_explicit_period_or_future_period_is_not_imported():
    text = "Total revenues in the quarter were RMB112.4 billion."
    assert extract_reported_facts(text, "https://example.com", "2026-08-24") == []
    assert extract_reported_facts(text + "quarter ended December 31, 2026", "https://example.com", "2026-08-24") == []


def test_pdd_attributable_profit_not_silently_mapped_to_total_profit():
    text = "Second quarter ended June 30, 2026. Total revenues in the quarter were RMB112.4 billion. Net income attributable to ordinary shareholders in the quarter was RMB20.2 billion."
    rows = extract_reported_facts(text, "https://example.com", "2026-08-24")
    assert {row["metric"] for row in rows} == {"营业收入", "归母净利润"}
    assert all(row["unit"] == "CNY" for row in rows)


def test_old_xbrl_is_supplemented_with_attributed_quarter_release(monkeypatch):
    from app.services import filing_facts, management_briefing
    class Response:
        def raise_for_status(self): pass
        def json(self): return {"cik": 1046179, "facts": {}}
    fact = extract_reported_facts("In US dollars, second quarter revenue was $40.20 billion for the quarter ended June 30, 2026", "https://www.sec.gov/release.htm", "2026-07-16")[0]
    monkeypatch.setattr(filing_facts.httpx, "get", lambda *a, **kw: Response())
    monkeypatch.setattr(filing_facts.cache, "get", lambda *a: None)
    monkeypatch.setattr(filing_facts.cache, "set", lambda *a: None)
    monkeypatch.setattr(management_briefing, "sec_briefings", lambda *a: ([{"disclosed_facts": [fact]}], []))
    result = filing_facts.get_facts("TSM")
    assert result["data_available"]
    assert result["rows"][0]["url"] == "https://www.sec.gov/release.htm"
    assert result["rows"][0]["period_type"] == "quarter"
