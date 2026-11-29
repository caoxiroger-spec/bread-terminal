"""Opt-in pytest plugin for an isolated CI run: -p tests.ci_environment.

Load before conftest/app imports so engines and settings cannot capture a
developer's database, model directory, credentials, or proxy configuration.
Ordinary local pytest runs retain their existing integration-test behavior.
"""
from __future__ import annotations

import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import pytest

_environment = pytest.MonkeyPatch()
_temporary: TemporaryDirectory | None = None


def pytest_load_initial_conftests(early_config):
    global _temporary
    _temporary = TemporaryDirectory(prefix="bread-ci-")
    root = Path(_temporary.name)
    (root / "models").mkdir()
    values = {
        "APP_ENV": "test",
        "SECRET_KEY": "ci-only-not-a-production-secret",
        "DATABASE_URL": f"sqlite:///{(root / 'test.db').as_posix()}",
        "EXCEL_MODEL_ROOT": str(root / "models"),
        "EXCEL_MODEL_ENABLED": "true",
        "EXPORT_OUTPUT_DIR": str(root / "exports"),
        "MARKET_DATA_PROVIDER": "mock",
        "PRICE_HISTORY_PROVIDER": "mock",
        "YAHOO_ENABLED": "false",
        "SEC_ENABLED": "false",
        "LLM_PROVIDER": "mock",
        "LLM_MODEL": "",
        "X_ENABLED": "false",
        "X_PROVIDER": "mock",
        "SEED_DEMO_DATA": "false",
        "DCF_CACHE_DISK": "0",
        "WORKBOOK_MONITOR_ENABLED": "0",
        "ALERT_MONITOR_ENABLED": "0",
        "STARTUP_BACKGROUND_REFRESH": "false",
        "CELERY_BEAT_SCHEDULE_ENABLED": "false",
        "REDIS_URL": "redis://127.0.0.1:1/0",
        "REDIS_CACHE_URL": "redis://127.0.0.1:1/1",
        "CELERY_BROKER_URL": "memory://",
        "CELERY_RESULT_BACKEND": "cache+memory://",
    }
    for key in (
        "MARKET_DATA_API_KEY", "ALPHAVANTAGE_API_KEY", "POLYGON_API_KEY", "FMP_API_KEY",
        "X_API_KEY", "X_API_KEY_SECRET", "X_BEARER_TOKEN", "X_ACCESS_TOKEN",
        "X_ACCESS_TOKEN_SECRET", "NEWSAPI_KEY", "LLM_API_KEY", "LLM_BASE_URL",
        "OPENAI_API_KEY", "OPENAI_BASE_URL", "CLAUDE_API_KEY", "GEMINI_API_KEY",
        "QWEN_API_KEY", "QWEN_BASE_URL", "DEEPSEEK_API_KEY", "DEEPSEEK_BASE_URL",
    ):
        values[key] = ""
    for key, value in values.items():
        _environment.setenv(key, value)
    for key in tuple(os.environ):
        if key.lower() in {"http_proxy", "https_proxy", "all_proxy", "no_proxy"}:
            _environment.delenv(key)


@pytest.fixture(autouse=True)
def isolated_ci_services(monkeypatch):
    from curl_cffi.requests import AsyncSession, Session
    from app.services import (
        cache,
        corporate_bonds,
        public_assumption_sources,
        storage_sector,
        workbook_workspace,
    )

    assert _temporary is not None
    cache_dir = Path(_temporary.name) / "data-cache"
    cache_dir.mkdir(exist_ok=True)
    monkeypatch.setattr(cache, "get_client", lambda: None)
    monkeypatch.setattr(cache, "_mem", {})
    monkeypatch.setattr(workbook_workspace, "MODEL_STORAGE", Path(_temporary.name) / "registered-models")
    monkeypatch.setattr(storage_sector, "CACHE_PATH", cache_dir / "storage_sector.json")
    monkeypatch.setattr(corporate_bonds, "CACHE_PATH", cache_dir / "corporate_bonds.json")
    monkeypatch.setattr(
        public_assumption_sources,
        "CACHE_PATH",
        cache_dir / "public_assumption_sources.json",
    )

    # yfinance uses libcurl, which bypasses pytest-socket's Python socket guard.
    def no_native_http(*args, **kwargs):
        raise AssertionError("Live HTTP is disabled in CI; mock the provider response")

    monkeypatch.setattr(Session, "request", no_native_http)
    monkeypatch.setattr(AsyncSession, "request", no_native_http)


def pytest_unconfigure(config):
    session = sys.modules.get("app.database.session")
    if session is not None:
        session.engine.dispose()
    if _temporary is not None:
        _temporary.cleanup()
    _environment.undo()
