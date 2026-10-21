"""后台任务:财务数据更新。"""
from __future__ import annotations

from app.tasks.celery_app import celery_app


@celery_app.task(name="app.tasks.financials.update_all")
def update_all():
    """每天更新所有 watchlist 公司的财务数据。"""
    return {"status": "ok", "note": "P1: will update financials for watchlist companies"}


@celery_app.task(name="app.tasks.financials.update_one")
def update_one(ticker: str):
    from app.services import company_service
    return company_service.get_financials(ticker, force_refresh=True)
