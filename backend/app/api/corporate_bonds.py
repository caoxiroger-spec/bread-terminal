"""Corporate bond market page API. Read-only; never writes workbooks."""
from __future__ import annotations

from fastapi import APIRouter, Query

from app.services import corporate_bonds

router = APIRouter(prefix="/bonds", tags=["corporate-bonds"])


@router.get("")
def get_bonds(ticker: str | None = Query(default=None), refresh: bool = Query(default=False)):
    return corporate_bonds.current_snapshot(refresh=refresh, ticker=ticker)


@router.post("/refresh")
def refresh_bonds():
    return corporate_bonds.request_refresh("manual")
