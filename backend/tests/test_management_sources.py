from app.services import management_briefing as briefing, filing_facts


def test_sec_identifiers_match_official_ticker_directory():
    assert filing_facts.resolve_cik("GLW") == "0000024741"
    assert filing_facts.resolve_cik("PDD") == "0001737806"


def test_facts_reject_different_issuer(monkeypatch):
    class Response:
        def raise_for_status(self): pass
        def json(self): return {"cik": 123, "facts": {}}
    monkeypatch.setattr(filing_facts.httpx, "get", lambda *a, **kw: Response())
    monkeypatch.setattr(filing_facts.cache, "get", lambda *a: None)
    monkeypatch.setattr(filing_facts.cache, "set", lambda *a: None)
    result = filing_facts.get_facts("PDD")
    assert not result["data_available"]
    assert result["rows"] == []
    assert "1737806" in result["source_url"]


def test_berkshire_date_anchor_uses_adjacent_release_title():
    raw = '<dl><dt><a href="aug0826.pdf">August 8, 2026</a><dd>Second Quarter Earnings 2026</dd></dt></dl>'
    links = briefing.discover_links(raw, "https://www.berkshirehathaway.com/news/2026news.html", {"www.berkshirehathaway.com"}, "BRK.B")
    assert len(links) == 1
    assert links[0][0].endswith("/news/aug0826.pdf")
    assert "Second Quarter Earnings" in links[0][2]


def test_branded_index_is_not_a_verified_management_article():
    raw = '<title>Quarterly Results - Arm</title><main><p>July 29, 2026</p><a href="transcript.pdf">Earnings transcript</a></main>'
    assert briefing.summarize_html(raw, "https://investors.arm.com/financials") is None


def test_newsroom_preview_is_not_returned_as_an_article(monkeypatch):
    raw = b'<h1>Company Announces Financial Results</h1><p>July 29, 2026</p><p>Company reported revenue of $10 billion.</p>'
    monkeypatch.setattr(briefing, "fetch_public", lambda url, hosts: (url, raw))
    monkeypatch.setattr(briefing, "sec_briefings", lambda *a: ([], []))
    monkeypatch.setattr(briefing.cache, "get_or_set", lambda key, ttl, loader: loader())
    result = briefing.get_briefing("NVDA")
    assert result["articles"] == []
    assert not result["data_available"]


def test_multiline_release_heading_is_preferred_to_section_heading():
    raw = '<title>Document</title><table><tr><td><font>MICRON TECHNOLOGY REPORTS\nRECORD RESULTS FOR THE THIRD QUARTER OF FISCAL 2026</font></td></tr></table><p>June 24, 2026</p><h2>Quarterly Business Unit Financial Results</h2><p>Revenue of $41.46 billion versus $23.86 billion for the prior quarter.</p>'
    result = briefing.summarize_html(raw, "https://www.sec.gov/release")
    assert result["title"].startswith("MICRON TECHNOLOGY REPORTS RECORD")


def test_release_title_split_across_two_centered_blocks():
    raw = '<title>Document</title><div><font>MICRON TECHNOLOGY, INC. REPORTS RECORD RESULTS FOR THE</font></div><div><font>THIRD QUARTER OF FISCAL 2026</font></div><p>June 24, 2026</p><h2>Quarterly Business Unit Financial Results</h2>'
    result = briefing.summarize_html(raw, "https://www.sec.gov/release")
    assert result["title"].endswith("FOR THE THIRD QUARTER OF FISCAL 2026")


def test_sec_styled_heading_and_filing_date_fallback():
    raw = '<html><title>ex991</title><div><b>Apple reports third quarter results</b></div><p>Quarter ended June 27, 2026.</p><p>Company reported revenue of $10 billion.</p></html>'
    result = briefing.summarize_html(raw, "https://www.sec.gov/Archives/ex991.htm", filed="2026-07-30")
    assert result["title"] == "Apple reports third quarter results"
    assert result["date"] == "2026-07-30"
    assert result["date_basis"] == "SEC 提交日期"
    assert "10" in result["key_points"][0]


def test_management_deck_negative_cash_flow_and_gaap_separation():
    raw = '<title>exhibit991</title><div>Q2 2026 Update</div><p>$0.4B GAAP operating income</p><p>Operating cash flow of $4.7B Free cash flow2 of negative $1.1B</p>'
    result = briefing.summarize_html(raw, "https://www.sec.gov/Archives/ex991.htm", "TSLA", "2026-07-22")
    assert result["title"] == "TSLA Q2 2026 Update"
    assert "负 1.1" in " ".join(result["key_points"])
    raw = '<h1>Micron Reports Record Results for the Third Quarter of Fiscal 2026</h1><p>June 24, 2026</p><p>Non-GAAP net income of $28.86 billion.</p>'
    result = briefing.summarize_html(raw, "https://www.sec.gov/Archives/ex991.htm")
    assert not any(point.startswith("GAAP 净利润") for point in result["key_points"])
    assert any(point.startswith("非 GAAP 净利润") for point in result["key_points"])


def test_sec_fallback_follows_only_exhibits_in_same_filing(monkeypatch):
    # This test mocks both HTTP boundaries; it must not depend on local SEC settings.
    monkeypatch.setattr(briefing.settings, "sec_enabled", True)
    class Response:
        def raise_for_status(self): pass
        def json(self):
            return {"cik": "0000320193", "filings": {"recent": {
                "form": ["8-K"], "items": ["2.02,9.01"], "filingDate": ["2026-07-30"],
                "accessionNumber": ["0000320193-26-000001"], "primaryDocument": ["aapl.htm"]}}}
    monkeypatch.setattr(briefing.httpx, "get", lambda *a, **kw: Response())
    visited = []
    def fetch(url, hosts):
        visited.append(url)
        if url.endswith("aapl.htm"):
            return url, b'<a href="ex991.htm">99.1</a><a href="https://other.test/ex991.htm">99.1</a>'
        return url, b'<b>Apple reports third quarter results</b><p>July 30, 2026</p><p>Company reported revenue of $10 billion.</p>'
    monkeypatch.setattr(briefing, "fetch_public", fetch)
    articles, errors = briefing.sec_briefings("AAPL")
    assert len(articles) == 1
    assert not errors
    assert len(visited) == 2
    assert all(url.startswith("https://www.sec.gov/Archives/edgar/data/320193/") for url in visited)


def test_sec_interim_6k_facts_are_available_without_annualizing():
    body = {"facts": {"ifrs-full": {"Revenue": {"units": {"TWD": [{
        "val": 900000000, "form": "6-K", "start": "2026-04-01", "end": "2026-06-30",
        "filed": "2026-08-14", "accn": "0001046179-26-000541"}]}}}}}
    rows = filing_facts.parse_facts(body, "1046179")
    assert len(rows) == 1
    assert rows[0]["period_type"] == "quarter"
    assert rows[0]["value"] == 900000000
