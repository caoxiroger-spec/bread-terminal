"""WP2 regressions: LAN origins, export safety, paths, Alembic, FX suffixes, Treasury URLs."""
from __future__ import annotations

import importlib.util
import os
import re
from configparser import ConfigParser
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect

from app.config import Settings, settings
from app.database.alembic_url import for_alembic_config
from app.security.local_origins import TRUSTED_ORIGIN_REGEX, is_trusted_origin
from app.services.fx import infer_quote_currency
from app.services.macro_rates import TREASURY_CSV, treasury_csv_urls, treasury_year_csv_url


def test_infer_quote_currency_keeps_korean_and_other_suffixes():
    assert infer_quote_currency("000660.KS") == "KRW"
    assert infer_quote_currency("005930.KS") == "KRW"
    assert infer_quote_currency("035420.KQ") == "KRW"
    assert infer_quote_currency("2330.TW") == "TWD"
    assert infer_quote_currency("2317.TWO") == "TWD"
    assert infer_quote_currency("7203.T") == "JPY"
    assert infer_quote_currency("002998") == "CNY"
    assert infer_quote_currency("00700") == "HKD"
    assert infer_quote_currency("002998.SZ") == "CNY"


def test_treasury_csv_urls_try_year_feeds_before_legacy():
    urls = treasury_csv_urls(2026)
    assert urls[0] == treasury_year_csv_url(2026)
    assert urls[1] == treasury_year_csv_url(2025)
    assert urls[2] == TREASURY_CSV
    assert urls[0] != urls[2]


@pytest.mark.parametrize(
    "origin",
    [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://192.168.1.24:3000",
        "http://10.0.0.8:3000",
        "http://172.16.4.2:3000",
        "http://bread.local",
        "http://cxdemacbook-pro.local:3000",
        "https://[::1]:3000",
    ],
)
def test_trusted_origin_allows_localhost_rfc1918_and_local(origin):
    assert is_trusted_origin(origin) is True
    assert re.fullmatch(TRUSTED_ORIGIN_REGEX, origin)


@pytest.mark.parametrize(
    "origin",
    [
        "https://evil.example",
        "http://example.com",
        "https://8.8.8.8",
        "https://google.com:443",
        "http://evil.local.example.com",
        "http://.local",
    ],
)
def test_trusted_origin_rejects_public_third_parties(origin):
    assert is_trusted_origin(origin) is False
    assert re.fullmatch(TRUSTED_ORIGIN_REGEX, origin) is None


def test_storage_sector_refresh_allows_lan_and_rejects_public_origin(monkeypatch):
    from app.database.init import create_tables
    from app.main import app
    from app.services import storage_sector

    monkeypatch.setattr(
        storage_sector,
        "request_refresh",
        lambda reason="manual": {"accepted": True, "reason": reason},
    )
    create_tables()
    with TestClient(app) as client:
        allowed = client.post(
            "/api/storage-sector/refresh",
            headers={"Origin": "http://192.168.1.24:3000"},
        )
        assert allowed.status_code == 202
        blocked = client.post(
            "/api/storage-sector/refresh",
            headers={"Origin": "https://evil.example"},
        )
        assert blocked.status_code == 403


def test_cors_allows_lan_origin_and_blocks_public_origin():
    from app.database.init import create_tables
    from app.main import app

    create_tables()
    with TestClient(app) as client:
        lan = client.get("/health", headers={"Origin": "http://192.168.1.8:3000"})
        assert lan.status_code == 200
        assert lan.headers.get("access-control-allow-origin") == "http://192.168.1.8:3000"
        public = client.get("/health", headers={"Origin": "https://evil.example"})
        assert public.status_code == 200
        assert public.headers.get("access-control-allow-origin") != "https://evil.example"


def test_export_request_rejects_invalid_scenario_and_unit():
    from app.database.init import create_tables
    from app.main import app

    create_tables()
    with TestClient(app) as client:
        bad_scenario = client.post(
            "/api/export/excel",
            json={"ticker": "NVDA", "scenario": "boom", "unit": "millions"},
        )
        assert bad_scenario.status_code == 422
        bad_unit = client.post(
            "/api/export/excel",
            json={"ticker": "NVDA", "scenario": "base", "unit": "trillion"},
        )
        assert bad_unit.status_code == 422


def test_export_status_omits_file_path_and_download_stays_in_export_dir(
    tmp_path, monkeypatch
):
    from app.services import excel_service

    monkeypatch.setattr(settings, "export_output_dir", str(tmp_path))
    job_id = "safejob12"
    inside = tmp_path / "inside.xlsx"
    inside.write_bytes(b"ok")
    outside = tmp_path.parent / "outside.xlsx"
    outside.write_bytes(b"no")
    with excel_service._LOCK:
        excel_service._JOBS[job_id] = {
            "file_id": job_id,
            "status": "completed",
            "progress": 100,
            "message": "导出完成",
            "created_at": None,
            "started_at": None,
            "finished_at": None,
            "ticker": "NVDA",
            "result": {
                "file_path": str(inside),
                "filename": "inside.xlsx",
                "sheets": [],
                "audit": {},
                "is_demo": False,
            },
            "error": None,
        }
        excel_service._JOBS["escaped"] = {
            "file_id": "escaped",
            "status": "completed",
            "progress": 100,
            "message": "导出完成",
            "created_at": None,
            "started_at": None,
            "finished_at": None,
            "ticker": "NVDA",
            "result": {
                "file_path": str(outside),
                "filename": "outside.xlsx",
                "sheets": [],
                "audit": {},
                "is_demo": False,
            },
            "error": None,
        }
    status = excel_service.get_export_status(job_id)
    assert "file_path" not in status
    assert excel_service.get_export_file_path(job_id) == inside.resolve()
    assert excel_service.get_export_file_path("escaped") is None

    from app.database.init import create_tables
    from app.main import app

    create_tables()
    with TestClient(app) as client:
        visible = client.get(f"/api/export/{job_id}")
        assert visible.status_code == 200
        assert "file_path" not in visible.json()
        blocked = client.get("/api/export/escaped/download")
        assert blocked.status_code == 404


def test_settings_paths_are_cwd_independent_and_drop_legacy_root(tmp_path, monkeypatch):
    configured = Settings(
        data_dir=str(tmp_path / "data"),
        export_output_dir="",
        excel_model_root="",
    )
    assert configured.resolved_data_dir() == (tmp_path / "data").resolve()
    # workbooks_dir prefers an existing backend/data/workbooks tree.
    legacy = Path(__file__).resolve().parents[1] / "data" / "workbooks"
    if legacy.is_dir():
        assert configured.workbooks_dir() == legacy
    else:
        assert configured.workbooks_dir() == (tmp_path / "data" / "workbooks").resolve()
    from app.config import _PROJECT_ROOT

    defaulted = Settings(data_dir="", export_output_dir="", excel_model_root="")
    assert defaulted.export_dir() == (_PROJECT_ROOT / "exports").resolve()
    assert defaulted.excel_model_dir() == (
        Path(__file__).resolve().parents[1] / "models"
    )
    import app.config as config_mod

    assert not hasattr(config_mod, "_LEGACY_EXCEL_MODEL_ROOT")
    source = Path(config_mod.__file__).read_text(encoding="utf-8")
    assert "workbudy" not in source


def test_alembic_config_escapes_percent_signs():
    raw = "postgresql+psycopg2://user:p%ass@localhost/db"
    escaped = for_alembic_config(raw)
    assert "%%" in escaped
    parser = ConfigParser()
    parser.read_string("[alembic]\nsqlalchemy.url = " + escaped + "\n")
    assert parser.get("alembic", "sqlalchemy.url") == raw


def test_alembic_upgrade_head_creates_tables_on_fresh_sqlite(tmp_path):
    db_path = tmp_path / "wp2_alembic.db"
    url = f"sqlite:///{db_path}"
    env = os.environ.copy()
    env["DATABASE_URL"] = url
    env["SEED_DEMO_DATA"] = "false"
    env["STARTUP_BACKGROUND_REFRESH"] = "false"
    import subprocess

    backend = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [str(backend / ".venv" / "bin" / "alembic"), "upgrade", "head"],
        cwd=str(backend),
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + "\n" + result.stderr
    from sqlalchemy import create_engine

    engine = create_engine(url)
    names = set(inspect(engine).get_table_names())
    engine.dispose()
    for required in (
        "alembic_version",
        "users",
        "companies",
        "workbook_workspaces",
        "workbook_registry",
        "alert_events",
    ):
        assert required in names, names


def test_seed_module_can_run_independently(monkeypatch):
    from app.tasks import seed

    monkeypatch.setattr(seed.settings, "seed_demo_data", False)
    assert seed.seed_demo()["status"] == "skipped"
    seed.run_seed_if_needed()


def test_supervise_resolves_repo_root_and_rotates_logs(tmp_path, monkeypatch):
    import sys

    supervise_path = Path(__file__).resolve().parents[2] / "mac-start" / "supervise.py"
    spec = importlib.util.spec_from_file_location("bread_supervise_wp2", supervise_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.ROOT == Path(__file__).resolve().parents[2]
    source = supervise_path.read_text(encoding="utf-8")
    assert "/Users/cx/bread-terminal" not in source
    assert "http://127.0.0.1:3000/" not in source
    log = tmp_path / "backend.log"
    log.write_bytes(b"x" * (module.LOG_MAX_BYTES + 1))
    module.rotate_log(log)
    assert not log.exists()
    assert (tmp_path / "backend.log.1").is_file()
    # A second overflow should produce .2 while keeping three generations max.
    log.write_bytes(b"y" * (module.LOG_MAX_BYTES + 1))
    module.rotate_log(log)
    log.write_bytes(b"z" * (module.LOG_MAX_BYTES + 1))
    module.rotate_log(log)
    log.write_bytes(b"w" * (module.LOG_MAX_BYTES + 1))
    module.rotate_log(log)
    existing = sorted(path.name for path in tmp_path.glob("backend.log*"))
    assert existing == ["backend.log.1", "backend.log.2", "backend.log.3"]


def test_resolve_node_works_when_path_has_no_node(tmp_path, monkeypatch):
    supervise_path = Path(__file__).resolve().parents[2] / "mac-start" / "supervise.py"
    spec = importlib.util.spec_from_file_location(
        "bread_supervise_wp2_node",
        supervise_path,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    fake = tmp_path / "node"
    fake.write_bytes(b"#!/bin/sh\n")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    monkeypatch.setenv("BREAD_NODE_EXE", str(fake))
    found = module.resolve_node()
    assert found == fake
    assert found.is_file() and os.access(found, os.X_OK)
    assert str(fake.parent) in module.runtime_path()
