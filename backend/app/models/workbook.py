"""Workbook-related tables registered on Base.metadata.

These tables previously lived on a separate MetaData in workbook_workspace
and were invisible to Base.metadata.create_all / Alembic.
"""
from __future__ import annotations

from sqlalchemy import (
    Column,
    Integer,
    JSON,
    String,
    Table,
    UniqueConstraint,
)

from app.database.base import Base

workbook_workspaces = Table(
    "workbook_workspaces",
    Base.metadata,
    Column("ticker", String(24), primary_key=True),
    Column("revision", Integer, nullable=False),
    Column("document", JSON, nullable=False),
)

workbook_workspace_history = Table(
    "workbook_workspace_history",
    Base.metadata,
    Column("ticker", String(24), primary_key=True),
    Column("revision", Integer, primary_key=True),
    Column("document", JSON, nullable=False),
)

workbook_registry = Table(
    "workbook_registry",
    Base.metadata,
    Column("ticker", String(24), primary_key=True),
    Column("payload", JSON),
)

workbook_price_events = Table(
    "workbook_price_events",
    Base.metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("ticker", String(24)),
    Column("payload", JSON),
)

workbook_price_states = Table(
    "workbook_price_states",
    Base.metadata,
    Column("ticker", String(24), primary_key=True),
    Column("payload", JSON),
)

workbook_peer_groups = Table(
    "workbook_peer_groups",
    Base.metadata,
    Column("ticker", String(24), primary_key=True),
    Column("peers", JSON),
)

workbook_news_events = Table(
    "workbook_news_events",
    Base.metadata,
    Column("id", Integer, primary_key=True),
    Column("ticker", String(24)),
    Column("article_id", String(100)),
    Column("payload", JSON),
    UniqueConstraint("ticker", "article_id"),
)

workbook_filing_sync = Table(
    "workbook_filing_sync",
    Base.metadata,
    Column("ticker", String(24), primary_key=True),
    Column("payload", JSON),
)

assumption_suggestions = Table(
    "assumption_suggestions",
    Base.metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("suggestion_id", String(64), nullable=False, unique=True),
    Column("ticker", String(24), nullable=False),
    Column("producer", String(64), nullable=False),
    Column("cell_key", String(80)),
    Column("event_key", String(240), nullable=False),
    Column("status", String(24), nullable=False),
    Column("payload", JSON, nullable=False),
    Column("updated_at", String(40), nullable=False),
)

assumption_suggestion_runs = Table(
    "assumption_suggestion_runs",
    Base.metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("ticker", String(24), nullable=False),
    Column("started_at", String(40), nullable=False),
    Column("finished_at", String(40)),
    Column("payload", JSON),
)

alert_events = Table(
    "alert_events",
    Base.metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("payload", JSON),
)
