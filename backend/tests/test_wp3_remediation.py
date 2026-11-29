"""WP3 regressions: polling API, cache, job/workspace caps, snapshot isolation."""
from __future__ import annotations

import time
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import cache
from app.services import excel_service
from app.services import storage_sector
from app.services import workbook_workspace as workspace
from app.api import news as news_api


@pytest.fixture(autouse=True)
def _reset_cache_client():
    yield
    cache._client = None
    cache._redis_checked_at = 0.0


def test_notifications_keep_legacy_event_contracts():
    with TestClient(app) as client:
        notifications = client.get("/api/system/notifications")
        assert notifications.status_code == 200
        body = notifications.json()
        assert set(body) >= {"prices", "news", "alerts"}
        assert isinstance(body["prices"], list)
        assert isinstance(body["news"], list)
        assert isinstance(body["alerts"], list)
        prices = client.get("/api/workbooks/monitor/events")
        news = client.get("/api/workbooks/monitor/news-events")
        alerts = client.get("/api/alerts/events")
        assert prices.status_code == 200
        assert news.status_code == 200
        assert alerts.status_code == 200
        assert isinstance(prices.json(), list)
        assert isinstance(news.json(), list)
        assert isinstance(alerts.json(), list)
        assert prices.json() == body["prices"]
        assert news.json() == body["news"]
        assert alerts.json() == body["alerts"]


def test_get_or_set_skips_none_but_caches_zero():
    calls = {"n": 0}

    def missing():
        calls["n"] += 1
        return None

    assert cache.get_or_set("wp3:none", 60, missing) is None
    assert cache.get("wp3:none") is None
    assert cache.get_or_set("wp3:none", 60, missing) is None
    assert calls["n"] == 2
    assert cache.get_or_set("wp3:zero", 60, lambda: 0) == 0
    assert cache.get("wp3:zero") == 0
    assert cache.get_or_set("wp3:empty", 60, lambda: {}) == {}
    cache.delete("wp3:none")
    cache.delete("wp3:zero")
    cache.delete("wp3:empty")


def test_redis_probe_retries_after_cooldown(monkeypatch):
    import redis

    # ci_environment stubs cache.get_client(); use the real implementation here.
    monkeypatch.setattr(cache, "get_client", cache._get_client_impl)
    cache._client = None
    cache._redis_checked_at = 0.0
    attempts = {"n": 0}

    def boom(*_args, **_kwargs):
        attempts["n"] += 1
        raise redis.ConnectionError("down")

    monkeypatch.setattr(cache.redis.Redis, "from_url", boom)
    assert cache.get_client() is None
    first = attempts["n"]
    assert first >= 1
    assert cache.get_client() is None
    assert attempts["n"] == first
    cache._redis_checked_at = time.monotonic() - 61
    assert cache.get_client() is None
    assert attempts["n"] == first + 1


def test_news_queries_are_isolated(monkeypatch):
    def fake_newsapi(query, _page_size):
        return [{
            "id": query,
            "title": query,
            "summary": "",
            "source": "test",
            "url": f"https://example.com/{query}",
            "image": None,
            "published_at": "2026-01-01T00:00:00",
            "tag": "财经",
            "is_real": True,
        }]

    monkeypatch.setattr(news_api, "_fetch_newsapi", fake_newsapi)
    monkeypatch.setattr(news_api, "_fetch_google_news", lambda *_args, **_kwargs: [])
    alpha = news_api.get_macro_news(q="alpha", limit=1)
    beta = news_api.get_macro_news(q="beta", limit=1)
    again = news_api.get_macro_news(q="alpha", limit=1)
    assert alpha["items"][0]["id"] == "alpha"
    assert beta["items"][0]["id"] == "beta"
    assert again.get("cached") is True
    assert again["items"][0]["id"] == "alpha"
    assert alpha.get("cached") is not True
    cache.delete(news_api._news_cache_key("alpha"))
    cache.delete(news_api._news_cache_key("beta"))


def test_excel_purges_expired_jobs_and_files():
    export_dir = excel_service.settings.export_dir()
    export_dir.mkdir(parents=True, exist_ok=True)
    stale_path = export_dir / "wp3-stale.xlsx"
    stale_path.write_bytes(b"xl")
    old_id = "old-job"
    fresh_id = "fresh-job"
    old_created = (datetime.now() - timedelta(hours=25)).isoformat()
    fresh_created = datetime.now().isoformat()
    with excel_service._LOCK:
        excel_service._JOBS.clear()
        excel_service._JOBS[old_id] = {
            "file_id": old_id,
            "status": "completed",
            "created_at": old_created,
            "result": {
                "file_path": str(stale_path),
                "filename": "stale.xlsx",
            },
        }
        excel_service._JOBS[fresh_id] = {
            "file_id": fresh_id,
            "status": "completed",
            "created_at": fresh_created,
            "result": None,
        }
        excel_service._purge_jobs()
        assert old_id not in excel_service._JOBS
        assert fresh_id in excel_service._JOBS
    assert not stale_path.exists()
    with excel_service._LOCK:
        excel_service._JOBS.clear()


def test_excel_caps_completed_jobs_at_one_hundred():
    with excel_service._LOCK:
        excel_service._JOBS.clear()
        base = datetime.now() - timedelta(minutes=10)
        for index in range(101):
            file_id = f"job-{index:03d}"
            excel_service._JOBS[file_id] = {
                "file_id": file_id,
                "status": "completed",
                "created_at": (base + timedelta(seconds=index)).isoformat(),
                "result": None,
            }
        excel_service._purge_jobs()
        assert len(excel_service._JOBS) == 100
        assert "job-000" not in excel_service._JOBS
        assert "job-100" in excel_service._JOBS
        excel_service._JOBS.clear()


def test_excel_insert_then_purge_keeps_new_job_at_cap():
    with excel_service._LOCK:
        excel_service._JOBS.clear()
        now = datetime.now().isoformat()
        for index in range(100):
            file_id = f"job-{index:03d}"
            excel_service._JOBS[file_id] = {
                "file_id": file_id,
                "status": "completed",
                "created_at": now,
                "result": None,
            }
        excel_service._JOBS["job-new"] = {
            "file_id": "job-new",
            "status": "pending",
            "created_at": datetime.now().isoformat(),
            "result": None,
        }
        excel_service._purge_jobs()
        assert len(excel_service._JOBS) == 100
        assert "job-new" in excel_service._JOBS
        assert "job-000" not in excel_service._JOBS
        excel_service._JOBS.clear()


def test_workbook_calculations_are_lru_capped_at_64():
    source = {"calculations": {}}
    cache_map = workspace.bind_calculation_cache(source)
    assert isinstance(cache_map, OrderedDict)
    for index in range(70):
        workspace.remember_calculation(cache_map, (("k", index),), {"index": index})
    assert len(cache_map) == 64
    assert (("k", 0),) not in cache_map
    assert (("k", 5),) not in cache_map
    assert (("k", 6),) in cache_map
    assert (("k", 69),) in cache_map
    workspace.remember_calculation(cache_map, (("k", 7),), {"index": 7})
    assert list(cache_map)[0] == (("k", 6),)
    assert list(cache_map)[-1] == (("k", 7),)
    workspace.remember_calculation(cache_map, (("k", 70),), {"index": 70})
    assert (("k", 6),) not in cache_map
    assert list(cache_map)[-1] == (("k", 70),)


def test_storage_snapshot_derives_stale_and_isolates_callers(tmp_path, monkeypatch):
    path = tmp_path / "storage_sector.json"
    monkeypatch.setattr(storage_sector, "CACHE_PATH", path)
    storage_sector._state = None
    storage_sector._aggregate = None
    stale_at = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()
    state = storage_sector.initial()
    state["sources"]["test-source"] = {
        "id": "test-source",
        "data": {
            "prices": [{
                "id": "ufs",
                "price": 1.25,
                "quoted_at": stale_at,
                "cadence": "daily",
            }],
            "events": [],
        },
        "last_success": stale_at,
    }
    storage_sector._remember_state(state)
    first = storage_sector.snapshot()
    assert first["prices"][0]["price"] == 1.25
    assert first["prices"][0]["stale"] is True
    first["prices"][0]["price"] = 999
    first["prices"][0]["stale"] = False
    first["updating"] = True
    second = storage_sector.snapshot()
    assert second["prices"][0]["price"] == 1.25
    assert second["prices"][0]["stale"] is True
    assert second is not first
    assert second["prices"] is not first["prices"]
    assert not path.exists()
    storage_sector._state = None
    storage_sector._aggregate = None
