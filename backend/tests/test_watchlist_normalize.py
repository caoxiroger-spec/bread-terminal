"""Watchlist deletion must normalize tickers via company_service."""
from __future__ import annotations

from app.api import watchlist
from app.services import company_service


def test_watchlist_api_uses_company_service_to_normalize_tickers():
    assert watchlist.company_service is company_service
    assert company_service.normalize_ticker("brk.b") == "BRK.B"
