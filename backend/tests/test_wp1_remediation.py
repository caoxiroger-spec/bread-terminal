"""WP1 regression: test isolation, data/FX accuracy, and database stability."""
from __future__ import annotations

import math
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine, text

from app.api.alerts import AlertCreateRequest
from app.database.session import apply_sqlite_pragmas
from app.providers.yahoo import market_time_from_yahoo
from app.services import fx as fx_service
from app.services.fx import infer_quote_currency
from app.services.macro_rates import parse_treasury_csv, treasury_year_csv_url


REPO_DATA = Path(__file__).resolve().parents[2] / "data"
CACHE_FILES = (
    "corporate_bonds.json",
    "storage_sector.json",
    "public_assumption_sources.json",
)


def _cache_stat():
    stats = {}
    for name in CACHE_FILES:
        path = REPO_DATA / name
        if path.exists():
            info = path.stat()
            stats[name] = (info.st_mtime_ns, info.st_size)
    return stats


def test_treasury_year_csv_url_includes_official_query():
    url = treasury_year_csv_url(2025)
    assert "daily-treasury-rates.csv" in url
    assert "type=daily_treasury_yield_curve" in url
    assert "field_tdr_date_value=2025" in url
    assert "_format=csv" in url


def test_parse_treasury_csv_sorts_mixed_formats_across_years():
    csv = (
        "Date,10 Yr\n"
        "11/25/2026,4.10\n"
        "12/31/2025,4.25\n"
        "N/A,4.00\n"
        "01/05/2026,4.20\n"
    )
    rows = parse_treasury_csv(csv)
    assert rows == [("2025-12-31", 4.25), ("2026-01-05", 4.20), ("2026-11-25", 4.10)]


def test_infer_quote_currency_for_ashare_and_hk():
    assert infer_quote_currency("002998.SZ") == "CNY"
    assert infer_quote_currency("600519.SH") == "CNY"
    assert infer_quote_currency("830001.BJ") == "CNY"
    assert infer_quote_currency("600000.SS") == "CNY"
    assert infer_quote_currency("0700.HK") == "HKD"
    assert infer_quote_currency("00700.HKG") == "HKD"
    assert infer_quote_currency("NVDA", "USD") == "USD"
    assert infer_quote_currency("NVDA") == "USD"
    assert infer_quote_currency("002998_SZ") == "CNY"


def test_fx_conversion_is_bidirectional_and_supports_hkd(monkeypatch):
    spots = {"USDCNY": 7.2, "USDHKD": 7.8}

    def fake_spot(pair: str):
        return spots.get(pair)

    monkeypatch.setattr(fx_service, "spot_rate", fake_spot)
    usd_to_cny = fx_service.convert(10, "USD", "CNY")
    assert usd_to_cny["value"] == pytest.approx(72.0)
    assert usd_to_cny["rate"] == pytest.approx(7.2)
    assert usd_to_cny["error"] is None

    cny_to_usd = fx_service.convert(72, "CNY", "USD")
    assert cny_to_usd["value"] == pytest.approx(10.0)
    assert cny_to_usd["rate"] == pytest.approx(1 / 7.2)

    usd_to_hkd = fx_service.convert(10, "USD", "HKD")
    assert usd_to_hkd["value"] == pytest.approx(78.0)

    hkd_to_cny = fx_service.convert(7.8, "HKD", "CNY")
    assert hkd_to_cny["value"] == pytest.approx(7.2)
    assert hkd_to_cny["error"] is None

    same = fx_service.convert(5, "CNY", "CNY")
    assert same["value"] == 5
    assert same["rate"] == 1.0

    missing = fx_service.convert(5, "USD", "JPY")
    assert missing["value"] is None
    assert missing["rate"] is None
    assert "unavailable" in (missing["error"] or "")


@pytest.mark.parametrize("target", [0, -1, float("inf"), float("nan")])
def test_alert_create_rejects_non_positive_or_non_finite_target(target):
    with pytest.raises(ValidationError):
        AlertCreateRequest(ticker="NVDA", condition="above", target=target)


def test_delete_alert_rejects_invalid_uuid_and_missing_id():
    from app.database.init import create_tables
    from app.main import app

    create_tables()
    with TestClient(app) as client:
        invalid = client.delete("/api/alerts/not-a-uuid")
        assert invalid.status_code == 422
        missing = client.delete(f"/api/alerts/{uuid.uuid4()}")
        assert missing.status_code == 404


def test_sqlite_pragmas_enable_wal_timeout_and_foreign_keys(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'pragma.db'}")
    apply_sqlite_pragmas(engine)
    with engine.connect() as connection:
        journal = connection.execute(text("PRAGMA journal_mode")).scalar()
        timeout = connection.execute(text("PRAGMA busy_timeout")).scalar()
        foreign_keys = connection.execute(text("PRAGMA foreign_keys")).scalar()
    assert str(journal).lower() == "wal"
    assert int(timeout) == 5000
    assert int(foreign_keys) == 1
    engine.dispose()


def test_market_providers_omit_mock_outside_test_or_mock_mode(monkeypatch):
    from app.config import settings
    from app.services import company_service

    monkeypatch.setattr(settings, "market_data_provider", "tencent")
    monkeypatch.setattr(settings, "app_env", "production")
    names = [provider.name for provider in company_service._market_providers()]
    assert "mock" not in names
    assert "tencent" in names

    monkeypatch.setattr(settings, "market_data_provider", "mock")
    monkeypatch.setattr(settings, "app_env", "production")
    names = [provider.name for provider in company_service._market_providers()]
    assert names[0] == "mock"


def test_yahoo_market_time_is_utc_iso():
    stamp = market_time_from_yahoo({"regularMarketTime": 1_700_000_000})
    parsed = datetime.fromisoformat(stamp)
    assert parsed.tzinfo is not None
    assert parsed.astimezone(timezone.utc).year == 2023

    aware = datetime(2026, 1, 5, 12, 0, tzinfo=timezone.utc)
    assert market_time_from_yahoo({"regularMarketTime": aware}) == aware.isoformat()
    assert market_time_from_yahoo({}) is None


def test_source_meta_retrieved_at_is_timezone_aware():
    from app.providers.base import SourceMeta

    meta = SourceMeta(provider="yahoo", source_type="market")
    assert meta.retrieved_at.tzinfo is not None


def test_workbook_tables_are_registered_on_base_metadata():
    from app.database.base import Base
    from app.models import workbook as workbook_models  # noqa: F401
    from app.services import workbook_workspace as workspace

    expected = {
        "workbook_workspaces",
        "workbook_workspace_history",
        "workbook_registry",
        "workbook_price_events",
        "workbook_price_states",
        "workbook_peer_groups",
        "workbook_news_events",
        "workbook_filing_sync",
        "assumption_suggestions",
        "assumption_suggestion_runs",
        "alert_events",
    }
    assert expected <= set(Base.metadata.tables)
    assert workspace.metadata is Base.metadata


def test_cache_writes_do_not_touch_repo_data_json(tmp_path, monkeypatch):
    from app.services import corporate_bonds, public_assumption_sources, storage_sector

    before = _cache_stat()
    cache_dir = tmp_path / "data-cache"
    cache_dir.mkdir()
    monkeypatch.setattr(storage_sector, "CACHE_PATH", cache_dir / "storage_sector.json")
    monkeypatch.setattr(corporate_bonds, "CACHE_PATH", cache_dir / "corporate_bonds.json")
    monkeypatch.setattr(
        public_assumption_sources,
        "CACHE_PATH",
        cache_dir / "public_assumption_sources.json",
    )
    storage_sector.CACHE_PATH.write_text("{}", encoding="utf-8")
    corporate_bonds.CACHE_PATH.write_text("{}", encoding="utf-8")
    public_assumption_sources.CACHE_PATH.write_text("{}", encoding="utf-8")
    after = _cache_stat()
    assert after == before
    assert not any(
        (REPO_DATA / name).read_bytes() == b"{}"
        for name in CACHE_FILES
        if (REPO_DATA / name).exists()
    )


def test_startup_refresh_flag_defaults_off_in_tests():
    from app.config import settings

    assert settings.startup_background_refresh is False
    assert os.environ.get("STARTUP_BACKGROUND_REFRESH", "").lower() in {"0", "false"}
    assert os.environ.get("APP_ENV") == "test"
    assert os.environ.get("MARKET_DATA_PROVIDER") == "mock"


def test_create_from_template_unlinks_workbook_when_registry_insert_fails(
    tmp_path, monkeypatch
):
    from io import BytesIO

    from openpyxl import Workbook

    from app.services import workbook_workspace as workspace

    book = Workbook()
    book.active.title = "估值摘要"
    assumptions = book.create_sheet("估值假设")
    assumptions["B2"] = "TMPL"
    book.create_sheet("利润表")
    raw = BytesIO()
    book.save(raw)
    book.close()

    source = {
        "bytes": raw.getvalue(),
        "registration": None,
        "cells": {
            "估值假设!B2": {
                "key": "估值假设!B2",
                "raw": "TMPL",
                "editable": True,
                "formula": None,
            }
        },
        "roles": {"summary": "估值摘要", "assumptions": "估值假设", "income": "利润表"},
        "sheets": [
            {"name": "估值摘要"},
            {"name": "估值假设"},
            {"name": "利润表"},
        ],
    }
    monkeypatch.setattr(workspace, "MODEL_STORAGE", tmp_path)
    monkeypatch.setattr(workspace, "canonical", lambda ticker: ticker)
    monkeypatch.setattr(workspace, "registration", lambda ticker: None)
    monkeypatch.setattr(workspace, "template", lambda ticker: source)
    monkeypatch.setattr(
        workspace,
        "list_models",
        lambda: [{"ticker": "TMPL", "currency": "USD"}],
    )
    from app.services import excel_model_service

    monkeypatch.setattr(excel_model_service, "_workbook_path", lambda ticker: None)

    class Boom:
        def __enter__(self):
            raise RuntimeError("registry unavailable")

        def __exit__(self, exc_type, exc, tb):
            return False

    monkeypatch.setattr(workspace.engine, "begin", lambda: Boom())
    path = tmp_path / "NEWCO" / "DCF_NEWCO_估值模型.xlsx"
    with pytest.raises(RuntimeError, match="registry unavailable"):
        workspace.create_from_template("NEWCO", "TMPL", "新公司")
    assert not path.exists()


def test_json_type_uses_postgres_variant():
    from sqlalchemy.dialects.postgresql import JSONB
    from sqlalchemy.dialects.sqlite import base as sqlite_base
    from sqlalchemy.dialects.postgresql.base import PGDialect

    from app.database.types import JSONBType, UUIDType

    pg = JSONBType.dialect_impl(PGDialect())
    sqlite = JSONBType.dialect_impl(sqlite_base.SQLiteDialect())
    assert isinstance(pg, JSONB)
    assert not isinstance(sqlite, JSONB)
    uuid_type = UUIDType()
    assert uuid_type.load_dialect_impl(PGDialect()).python_type is uuid.UUID
