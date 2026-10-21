"""管理层指引(Management Guidance)API。

提供管理层指引相关的官方资源导航:
电话会录音、管理层访谈等公开链接(数据诚实,不伪造指引数字)。
"""
from __future__ import annotations

from fastapi import APIRouter

from app.services import company_service, guidance_service

router = APIRouter(prefix="/company/{ticker}/guidance", tags=["guidance"])


@router.get("")
def get_guidance(ticker: str):
    company_name = ""
    try:
        profile = company_service.get_profile(ticker)
        company_name = profile.get("name") or ""
    except Exception:
        pass
    return guidance_service.get_guidance(ticker, company_name)
