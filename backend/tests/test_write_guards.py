"""Inner write token and refresh/AI rate limits, without breaking local or LAN use."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.database.init import create_tables
from app.security.write_guards import reset_rate_limits


@pytest.fixture(autouse=True)
def _reset_limits_and_token(monkeypatch):
    reset_rate_limits()
    monkeypatch.setattr(settings, "write_guard_token", "")
    monkeypatch.setattr(settings, "write_guard_header", "X-Bread-Write-Token")
    yield
    reset_rate_limits()
    monkeypatch.setattr(settings, "write_guard_token", "")


def test_write_token_is_optional_so_local_and_lan_posts_keep_working(monkeypatch):
    from app.main import app
    from app.services import corporate_bonds

    monkeypatch.setattr(
        corporate_bonds,
        "request_refresh",
        lambda reason="manual": {"status": "started", "reason": reason, "model_write": False},
    )
    create_tables()
    with TestClient(app) as client:
        local = client.post("/api/bonds/refresh")
        lan = client.post("/api/bonds/refresh", headers={"Origin": "http://127.0.0.1:3000"})
    assert local.status_code == 200
    assert lan.status_code == 200
    assert local.json()["status"] == "started"


def test_configured_write_token_is_required_for_writes_but_not_gets(monkeypatch):
    from app.main import app
    from app.services import corporate_bonds

    monkeypatch.setattr(settings, "write_guard_token", "secret-token")
    monkeypatch.setattr(
        corporate_bonds,
        "request_refresh",
        lambda reason="manual": {"status": "started", "reason": reason, "model_write": False},
    )
    create_tables()
    with TestClient(app) as client:
        missing = client.post("/api/bonds/refresh", headers={"Origin": "http://127.0.0.1:3000"})
        wrong = client.post(
            "/api/bonds/refresh",
            headers={"Origin": "http://127.0.0.1:3000", "X-Bread-Write-Token": "nope"},
        )
        ok = client.post(
            "/api/bonds/refresh",
            headers={"Origin": "http://127.0.0.1:3000", "X-Bread-Write-Token": "secret-token"},
        )
        read = client.get("/api/bonds")
    assert missing.status_code == 403
    assert wrong.status_code == 403
    assert ok.status_code == 200
    assert ok.json()["status"] == "started"
    assert read.status_code == 200


def test_refresh_and_ai_rate_limits(monkeypatch):
    from app.main import app
    from app.services import corporate_bonds

    monkeypatch.setenv("BREAD_TEST_RATE_LIMITS", "1")
    monkeypatch.setattr(settings, "write_rate_limit_refresh_per_minute", 2)
    monkeypatch.setattr(settings, "write_rate_limit_ai_per_minute", 2)
    monkeypatch.setattr(
        corporate_bonds,
        "request_refresh",
        lambda reason="manual": {"status": "started", "reason": reason, "model_write": False},
    )
    create_tables()
    with TestClient(app) as client:
        first = client.post("/api/bonds/refresh")
        second = client.post("/api/bonds/refresh")
        third = client.post("/api/bonds/refresh")
        workbook_save = client.post("/api/workbooks", json={})
    assert first.status_code == 200
    assert second.status_code == 200
    assert third.status_code == 429
    # Unrelated writes are not covered by the refresh/AI limiter.
    assert workbook_save.status_code != 429
