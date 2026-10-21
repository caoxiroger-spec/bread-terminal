from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api import company
from app.providers import registry


def test_clean_points_excludes_old_future_nonfinite_and_invalid_prices():
    today = date(2026, 9, 9)
    points = [
        {"date": "2011-06-02", "close": 19.02},
        {"date": "2026-09-09", "close": 224.61},
        {"date": "2026-09-10", "close": 999},
        {"date": "2026-09-08", "close": float("nan")},
        {"date": "2026-09-07", "close": -20},
        {"date": "2026-09-06", "close": True},
        {"date": "bad", "close": 5}, None,
    ]
    assert company._clean_price_points(points, "1Y", today) == [{"date": "2026-09-09", "close": 224.61}]


def test_clean_points_sorts_deduplicates_and_limits_single_day():
    points = [{"date": "2026-09-09", "close": 225}, {"date": "2026-09-08", "close": 226}, {"date": "2026-09-09", "close": 224}]
    assert company._clean_price_points(points, "1D", date(2026, 9, 9)) == [{"date": "2026-09-09", "close": 224}]
    assert company._clean_price_points(points, "1Y", date(2026, 9, 9))[0]["date"] == "2026-09-08"


def test_ytd_uses_calendar_year():
    points = [{"date": "2025-12-31", "close": 100}, {"date": "2026-01-02", "close": 110}]
    assert company._clean_price_points(points, "YTD", date(2026, 9, 9)) == [points[1]]


@pytest.fixture
def history(monkeypatch):
    state = {"values": {}, "calls": 0}
    points = [{"date": (date.today() - timedelta(days=1)).isoformat(), "close": 225}, {"date": date.today().isoformat(), "close": 224}]
    def get_history(ticker, period):
        state["calls"] += 1
        return points
    monkeypatch.setattr(company.cache, "get", state["values"].get)
    monkeypatch.setattr(company.cache, "set", lambda key, value, ttl: state["values"].__setitem__(key, value))
    monkeypatch.setattr(company.cache, "delete", lambda key: state["values"].pop(key, None))
    monkeypatch.setattr(registry, "get_price_history_provider", lambda: SimpleNamespace(name="fixture", get_price_history=get_history))
    return state, points


def test_legacy_cache_is_not_reused(history):
    state, points = history
    state["values"]["price_history:NVDA:1Y"] = {"data_available": True, "points": [{"date": "2011-06-02", "close": 19.02}]}
    result = company.get_price_history("NVDA", "1Y")
    assert result["points"] == points
    assert state["calls"] == 1


def test_invalid_current_cache_is_refetched(history):
    state, points = history
    state["values"]["price_history:v2:NVDA:1Y"] = {"data_available": True, "points": [{"date": "2011-06-02", "close": 19.02}, points[-1]]}
    assert company.get_price_history("NVDA", "1Y")["points"] == points
    assert state["calls"] == 1


def test_valid_cache_and_lowercase_range_share_one_request(history):
    state, _ = history
    first = company.get_price_history("NVDA", "1y")
    second = company.get_price_history("NVDA", "1Y")
    assert first == second
    assert first["source"] == "fixture"
    assert state["calls"] == 1


def test_unsupported_range_is_explicit():
    with pytest.raises(HTTPException) as error:
        company.get_price_history("NVDA", "10Q")
    assert error.value.status_code == 422
