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
