"""Helpers for Alembic's ConfigParser-based sqlalchemy.url handling."""
from __future__ import annotations


def for_alembic_config(url: str) -> str:
    """Escape % as %% so passwords or paths are not treated as interpolation."""
    return (url or "").replace("%", "%%")
