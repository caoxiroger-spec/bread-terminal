from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services import corporate_bonds as bonds

FIXTURES = Path(__file__).parent / "fixtures" / "corporate_bonds"


def load(name):
    return json.loads((FIXTURES / name).read_text())


def test_extract_isin_and_reject_invalid():
    assert bonds.extract_isin("XFRA:US67066GAF19") == "US67066GAF19"
    assert bonds.extract_isin("US67066GAF19") == "US67066GAF19"
    assert bonds.extract_isin("NVDA") is None
    assert bonds.extract_isin("XFRA:US67066G1040") == "US67066G1040"  # equity ISIN format is valid but later filtered by type


def test_classify_accepts_issuer_and_rejects_etp_or_foreign_name():
    profile = bonds.ISSUER_PROFILES["NVDA"]
    accepted = bonds.classify_hit(profile, "NVIDIA Corp. 2,85% 20/30", "US67066GAF19")
    assert accepted["issuer_kind"] == "parent"
    assert accepted["issuer_name"].startswith("NVIDIA")
    assert bonds.classify_hit(profile, "Leverage Shares 3x NVIDIA ETP Securities", "XS2820604770") is None
    assert bonds.classify_hit(profile, "Apple Inc. 4,75% 25/35", "US037833FB15") is None


def test_classify_related_subsidiary_is_not_parent():
    brk = bonds.ISSUER_PROFILES["BRK.B"]
    finance = bonds.classify_hit(brk, "Berkshire Hathaway Finance Corp. 3,85% 22/52", "US084664DB47")
    assert finance["issuer_kind"] == "related"
    assert "Finance" in finance["issuer_name"]
    assert "未核验" in finance["relationship"]
    parent = bonds.classify_hit(brk, "Berkshire Hathaway Inc. 2,75% 20/30", "US084670BF38")
    assert parent["issuer_kind"] == "parent"
    tsm = bonds.classify_hit(bonds.ISSUER_PROFILES["TSM"], "TSMC Global Ltd. 4,625% 22/32", "USG91139AL26")
    assert tsm["issuer_kind"] == "related"
    assert "未核验担保" in tsm["relationship"]


def test_pick_hits_dedups_venues_and_keeps_real_nvda_bonds():
    rows = load("search_etp.json")
    hits, rejected = bonds.pick_hits(bonds.ISSUER_PROFILES["NVDA"], rows)
    isins = [hit["isin"] for hit in hits]
    assert isins.count("US67066GAF19") == 1
    assert all(hit["mic"] == "XFRA" for hit in hits if hit["isin"] == "US67066GAF19")
    assert any("Leverage" in (row.get("name") or "") or "ETP" in (row.get("name") or "") or "ETP" in (row.get("reason") or "") for row in rejected) or all(
        "ETP" not in (hit["name"] or "") for hit in hits
    )
    assert all("ETP" not in hit["name"] for hit in hits)


def test_assemble_distinguishes_coupon_from_official_yield_and_units():
    price = load("price_nvda.json")
    terms = load("data_nvda.json")
    hit = {"isin": "US67066GAF19", "name": "NVIDIA Corp. 2,85% 20/30", "mic": "XFRA", "exchange": "Frankfurt", "issuer_name": "NVIDIA Corp.", "issuer_kind": "parent", "ticker": "NVDA", "stock_name": "NVIDIA Corporation", "relationship": "parent"}
    bond = bonds.assemble_bond(hit, price, terms, "2026-11-25T04:00:00+00:00", "2026-11-25T04:00:00+00:00", [])
    assert bond["coupon_percent"] == 2.85
    assert bond["yield_pa_percent"] == pytest.approx(5.58426145603261)
    assert bond["coupon_percent"] != bond["yield_pa_percent"]
    assert bond["price_unit"] == "每100面值"
    assert bond["clean_price"] == pytest.approx(91.98)
    assert bond["dirty_price"] == pytest.approx(92.41541666666667)
    assert bond["price"]["quote_time"] == "2026-11-24T08:00:30+01:00"
    assert bond["retrieved_at"] != bond["price"]["quote_time"]
    assert bond["yield_is_ytm"] is False
    assert "YTM" in bond["yield_disclaimer"]
    assert "票息" in bond["yield_disclaimer"]
    assert bond["maturity"] == "2030-04-01"
    assert bond["interest_payment_cycle"] == 2
    assert bond["coupon_type"].startswith("固定")
    assert bond["cusip"] == "67066GAF1"
    assert bond["model_write"] is False
    assert bond["issue_volume"] is None
    assert bond["rating"] is None
    assert bond["ytw"] is None


def test_missing_price_and_yield_are_explicit_gaps():
    hit = {"isin": "US67066GAF19", "name": "NVIDIA Corp. 2,85% 20/30", "mic": "XFRA", "issuer_name": "NVIDIA Corp.", "issuer_kind": "parent"}
    bond = bonds.assemble_bond(hit, {}, {}, "2026-11-25T04:00:00+00:00", "2026-11-25T04:00:00+00:00", [])
    assert bond["clean_price"] is None
    assert bond["yield_pa_percent"] is None
    assert any("无可用公开价格" in gap for gap in bond["gaps"])
    assert any("不把票息当作收益率" in gap for gap in bond["gaps"])


def test_cache_fallback_keeps_last_success(tmp_path, monkeypatch):
    monkeypatch.setattr(bonds, "CACHE_PATH", tmp_path / "corporate_bonds.json")
    bonds._cache.clear()
    bonds._loaded = False
    previous = {"ticker": "NVDA", "bonds": [{"isin": "US67066GAF19", "clean_price": 91.98}], "retrieved_at": "2026-11-25T03:00:00+00:00", "last_checked_at": "2026-11-25T03:00:00+00:00", "stale": False}
    bonds.cache_put("issuer:NVDA", previous)

    def boom(*_args, **_kwargs):
        raise RuntimeError("source down")

    monkeypatch.setattr(bonds, "fetch_search", boom)
    result = bonds.snapshot_issuer("NVDA", refresh=True)
    assert result["stale"] is True
    assert result["bonds"][0]["isin"] == "US67066GAF19"
    assert result["bonds"][0]["clean_price"] == 91.98
    assert "保留上次成功" in (result.get("error") or "")


def test_snapshot_does_not_write_workbooks(tmp_path, monkeypatch):
    monkeypatch.setattr(bonds, "CACHE_PATH", tmp_path / "corporate_bonds.json")
    bonds._cache.clear()
    bonds._loaded = False
    written = []
    original_write = Path.write_bytes

    def track(self, *args, **kwargs):
        written.append(str(self))
        if str(self).endswith(".xlsx"):
            raise AssertionError(f"must not write workbook: {self}")
        return original_write(self, *args, **kwargs)

    monkeypatch.setattr(Path, "write_bytes", track)
    monkeypatch.setattr(bonds, "fetch_search", lambda query, limit=100: load("search_nvidia.json") if "NVIDIA" in query or "67066G" in query else [])
    monkeypatch.setattr(bonds, "fetch_price", lambda isin, mic="XFRA": load("price_nvda.json") if isin == "US67066GAF19" else {})
    monkeypatch.setattr(bonds, "fetch_bond_data", lambda isin: load("data_nvda.json") if isin == "US67066GAF19" else {})
    result = bonds.snapshot_issuer("NVDA", refresh=True)
    assert result["model_write"] is False
    assert result["bonds"]
    assert all(bond.get("model_write") is False for bond in result["bonds"])
    assert any(bond["isin"] == "US67066GAF19" and bond["yield_pa_percent"] for bond in result["bonds"])
    assert not any(path.endswith(".xlsx") for path in written)


def test_universe_fallback_note_when_watchlist_empty(monkeypatch):
    monkeypatch.setattr(bonds, "watchlist_entries", lambda: [])
    universe = bonds.resolve_universe()
    assert universe["source"] == "workbook_catalog"
    assert universe["tickers"] == bonds.WORKBOOK_UNIVERSE
    assert "关注列表为空" in universe["note"]
    assert "NVDA" in universe["note"] and "PDD" in universe["note"]



def _reset_bonds_state(tmp_path, monkeypatch):
    monkeypatch.setattr(bonds, "CACHE_PATH", tmp_path / "corporate_bonds.json")
    bonds._cache.clear()
    bonds._loaded = False
    bonds._warming = False
    bonds._stop.clear()
    bonds._refresh_state.update({"status": "idle", "started_at": None, "finished_at": None, "error": None})


def test_current_snapshot_is_strictly_read_only_even_when_stale_or_refresh_requested(tmp_path, monkeypatch):
    _reset_bonds_state(tmp_path, monkeypatch)
    stale = {
        "universe": {"source": "test", "tickers": ["NVDA"]},
        "issuers": [{"ticker": "NVDA", "bonds": [{"isin": "US67066GAF19"}]}],
        "last_checked_at": "2020-01-01T00:00:00+00:00",
        "stale": True,
    }
    bonds.CACHE_PATH.write_text(json.dumps({"snapshot": stale}), encoding="utf-8")
    before = bonds.CACHE_PATH.read_bytes()
    started = []

    def forbidden(reason="manual"):
        started.append(reason)
        raise AssertionError(f"GET/current_snapshot must not start a refresh: {reason}")

    persisted = []
    original_persist = bonds.persist_cache

    def track_persist():
        persisted.append("persist")
        return original_persist()

    monkeypatch.setattr(bonds, "request_refresh", forbidden)
    monkeypatch.setattr(bonds, "persist_cache", track_persist)

    result = bonds.current_snapshot(refresh=True)
    again = bonds.current_snapshot(refresh=False)
    assert started == []
    assert persisted == []
    assert bonds.CACHE_PATH.read_bytes() == before
    assert result["issuers"][0]["ticker"] == "NVDA"
    assert again["issuers"][0]["ticker"] == "NVDA"


def test_get_bonds_api_does_not_start_refresh_or_rewrite_cache(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app.database.init import create_tables
    from app.main import app

    _reset_bonds_state(tmp_path, monkeypatch)
    payload = {
        "snapshot": {
            "universe": {"source": "test", "tickers": ["NVDA"]},
            "issuers": [{"ticker": "NVDA", "bonds": [{"isin": "US67066GAF19"}]}],
            "last_checked_at": "2020-01-01T00:00:00+00:00",
            "stale": True,
        }
    }
    bonds.CACHE_PATH.write_text(json.dumps(payload), encoding="utf-8")
    before = bonds.CACHE_PATH.read_bytes()
    started = []
    monkeypatch.setattr(bonds, "request_refresh", lambda reason="manual": started.append(reason) or {"status": "started", "reason": reason})
    create_tables()
    with TestClient(app) as client:
        plain = client.get("/api/bonds")
        flagged = client.get("/api/bonds?refresh=true")
    assert plain.status_code == 200
    assert flagged.status_code == 200
    assert started == []
    assert bonds.CACHE_PATH.read_bytes() == before
    assert plain.json()["issuers"][0]["ticker"] == "NVDA"
    assert flagged.json()["issuers"][0]["ticker"] == "NVDA"


def test_build_snapshot_replaces_cache_file_only_after_complete_refresh(tmp_path, monkeypatch):
    _reset_bonds_state(tmp_path, monkeypatch)
    previous = {
        "snapshot": {
            "universe": {"source": "previous", "tickers": ["OLD"]},
            "issuers": [{"ticker": "OLD", "bonds": []}],
            "partial": False,
            "last_checked_at": "2020-01-01T00:00:00+00:00",
        },
        "issuer:OLD": {"ticker": "OLD", "bonds": []},
    }
    bonds.CACHE_PATH.write_text(json.dumps(previous), encoding="utf-8")
    before = bonds.CACHE_PATH.read_bytes()
    persist_calls = []
    original_persist = bonds.persist_cache

    def track_persist():
        persist_calls.append(bonds.CACHE_PATH.read_bytes())
        return original_persist()

    monkeypatch.setattr(bonds, "persist_cache", track_persist)
    monkeypatch.setattr(
        bonds,
        "resolve_universe",
        lambda: {"source": "test", "note": "", "tickers": ["NVDA", "AAPL"], "names": {"NVDA": "NVIDIA", "AAPL": "Apple"}},
    )
    mid_file_states = []

    def fake_snapshot(ticker, refresh=False, persist=True):
        mid_file_states.append(bonds.CACHE_PATH.read_bytes())
        payload = {
            "ticker": ticker,
            "bonds": [{"isin": f"TEST{ticker}", "model_write": False}],
            "last_checked_at": bonds.now(),
            "stale": False,
            "model_write": False,
        }
        return bonds.cache_put(f"issuer:{ticker}", payload, persist=persist)

    monkeypatch.setattr(bonds, "snapshot_issuer", fake_snapshot)
    result = bonds.build_snapshot(refresh=True)
    after = bonds.CACHE_PATH.read_bytes()
    assert mid_file_states == [before, before]
    assert persist_calls == [before]
    assert after != before
    assert result["partial"] is False
    assert [issuer["ticker"] for issuer in result["issuers"]] == ["NVDA", "AAPL"]
    stored = json.loads(after.decode("utf-8"))
    assert stored["snapshot"]["partial"] is False
    assert "issuer:NVDA" in stored and "issuer:AAPL" in stored


def test_stopped_refresh_does_not_replace_complete_cache_file(tmp_path, monkeypatch):
    _reset_bonds_state(tmp_path, monkeypatch)
    previous = {"snapshot": {"partial": False, "issuers": [{"ticker": "OLD"}], "last_checked_at": "2020-01-01T00:00:00+00:00"}}
    bonds.CACHE_PATH.write_text(json.dumps(previous), encoding="utf-8")
    before = bonds.CACHE_PATH.read_bytes()
    monkeypatch.setattr(bonds, "resolve_universe", lambda: {"source": "test", "note": "", "tickers": ["NVDA"], "names": {}})
    monkeypatch.setattr(
        bonds,
        "snapshot_issuer",
        lambda ticker, refresh=False, persist=True: bonds.cache_put(
            f"issuer:{ticker}",
            {"ticker": ticker, "bonds": [], "last_checked_at": bonds.now(), "stale": False, "model_write": False},
            persist=persist,
        ),
    )
    bonds._stop.set()
    result = bonds.build_snapshot(refresh=True)
    assert result["partial"] is True
    assert bonds.CACHE_PATH.read_bytes() == before
