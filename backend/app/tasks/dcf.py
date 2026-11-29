"""后台任务:DCF 重算。"""
from __future__ import annotations

from app.tasks.celery_app import celery_app


@celery_app.task(name="app.tasks.dcf.recalc_all")
def recalc_all():
    """Placeholder. Not on beat_schedule until a safe recalc exists."""
    return {"status": "idle", "note": "P1: will recalc DCF for watchlist companies"}


@celery_app.task(name="app.tasks.dcf.recalc_one")
def recalc_one(ticker: str):
    from app.schemas.dcf import DCFCalculateRequest
    from app.services import company_service, dcf_service
    market = company_service.get_market(ticker)
    price = market.get("price")
    # 占位:P1 阶段读取已存假设
    req = DCFCalculateRequest(
        ticker=ticker,
        base_revenue=1000.0,
        base_ebit=200.0,
        base_da=50.0,
        base_capex=70.0,
        base_nwc_change=30.0,
    )
    return dcf_service.calculate(req, price=price).model_dump()
