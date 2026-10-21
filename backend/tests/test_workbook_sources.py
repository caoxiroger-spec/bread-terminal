from datetime import datetime, timezone
import pytest
from sqlalchemy import create_engine
from app.providers import tencent
from app.services import filing_facts, comparable_companies as peers, workbook_workspace as workspace


def test_price_comparison_rejects_stale_missing_and_future_quote_times(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from app.services import workbook_monitor
    now = datetime.now(timezone.utc)
    for timestamp in (None, (now - timedelta(days=6)).isoformat(), (now + timedelta(hours=1)).isoformat(), now.replace(tzinfo=None).isoformat()):
        monkeypatch.setattr(workbook_monitor.company_service, "get_market", lambda *args: {"price": 100, "currency": "USD", "data_available": True, "market_time": timestamp})
        result = workbook_monitor.quote("NVDA", "USD")
        assert result["valuation_price"] is None
        assert result["quote_error"]
    monkeypatch.setattr(workbook_monitor.company_service, "get_market", lambda *args: {"price": 100, "currency": "USD", "data_available": True, "market_time": now.isoformat()})
    assert workbook_monitor.quote("NVDA", "USD")["valuation_price"] == 100


def test_external_websites_cannot_preflight_workbook_writes():
    from fastapi.testclient import TestClient
    from app.main import app
    client = TestClient(app)
    request_headers = {"Origin": "https://untrusted.example", "Access-Control-Request-Method": "PUT", "Access-Control-Request-Headers": "content-type"}
    assert client.options("/api/workbooks/NVDA", headers=request_headers).status_code == 400
    request_headers["Origin"] = "http://127.0.0.1:3001"
    assert client.options("/api/workbooks/NVDA", headers=request_headers).status_code == 200


def test_us_quote_has_dst_aware_timezone(monkeypatch):
    parts = [""] * 63
    parts[3], parts[35], parts[30] = "224.5", "USD", "2026-09-09 12:53:00"
    monkeypatch.setattr(tencent, "_fetch_quote", lambda ticker: parts)
    time = tencent.TencentMarketProvider().get_market_snapshot("NVDA")["market_time"]
    assert time.astimezone(timezone.utc) == datetime(2026, 9, 9, 16, 53, tzinfo=timezone.utc)
    parts[30] = "2026-01-09 12:53:00"
    time = tencent.TencentMarketProvider().get_market_snapshot("NVDA")["market_time"]
    assert time.astimezone(timezone.utc).hour == 17


def test_ifrs_units_and_source_standard_are_not_discarded():
    item = {"val": 1200, "form": "20-F", "start": "2024-01-01", "end": "2024-12-31", "filed": "2025-04-17", "accn": "0000000001-25-000001"}
    rows = filing_facts.parse_facts({"facts": {"ifrs-full": {"Revenue": {"units": {"TWD": [item]}}}}}, "1046179")
    assert len(rows) == 1
    assert rows[0]["unit"] == "TWD"
    assert rows[0]["accounting_standard"] == "ifrs-full"
    assert rows[0]["period_type"] == "annual"


def test_custom_peer_group_persists_and_benchmark_excludes_target(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'peers.db'}")
    monkeypatch.setattr(workspace, "engine", engine)
    monkeypatch.setattr(peers.cache, "get_or_set", lambda key, ttl, fetch: fetch())
    monkeypatch.setattr(peers.company_service, "get_market", lambda ticker: {"data_available": True, "price": 100, "pe_ratio": {"NVDA": 100, "AMD": 10, "AVGO": 20}[ticker]})
    monkeypatch.setattr(peers.public_estimates, "get_statistics", lambda ticker: {"forward_pe": 5, "ratio_source_url": "https://example.com"})
    peers.save_selection("NVDA", ["AMD", "AVGO", "AMD", "NVDA"])
    assert peers.selection("NVDA") == ["AMD", "AVGO"]
    result = peers.get_comparables("NVDA")
    assert result["median_pe"] == 15
    assert result["median_pe_sample"] == 2
    assert result["rows"][0]["forward_pe"] == 5
    with pytest.raises(ValueError): peers.save_selection("NVDA", ["../private"])
    peers.save_selection("NVDA", [])
    assert peers.selection("NVDA") is None
    engine.dispose()
