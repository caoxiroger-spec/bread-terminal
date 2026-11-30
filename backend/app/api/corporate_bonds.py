"""Corporate bond market page API. GET is strictly read-only; never writes workbooks."""
from __future__ import annotations

from fastapi import APIRouter, Query, Request

from app.security import reject_untrusted_origin
from app.services import corporate_bonds

router = APIRouter(prefix="/bonds", tags=["corporate-bonds"])


@router.get("")
def get_bonds(ticker: str | None = Query(default=None), refresh: bool = Query(default=False)):
    # `refresh` is ignored so opening the page or GETting this path cannot start a write.
    return corporate_bonds.current_snapshot(refresh=refresh, ticker=ticker)


@router.post("/refresh")
def refresh_bonds(request: Request):
    reject_untrusted_origin(request)
    return corporate_bonds.request_refresh("manual")
