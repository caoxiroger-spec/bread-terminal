"""Management discussion and attributable external research feeds."""
from __future__ import annotations

from fastapi import APIRouter

from app.services import company_service, management_discussion_service

router = APIRouter(prefix="/company/{ticker}/management-discussion", tags=["management"])


@router.get("")
def get_management_discussion(ticker: str):
    company_name = ""
    try:
        company_name = company_service.get_profile(ticker).get("name") or ""
    except Exception:
        pass
    return management_discussion_service.get_management_discussion(ticker, company_name)
