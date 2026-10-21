"""后台任务:价格刷新。"""
from __future__ import annotations

from app.tasks.celery_app import celery_app


@celery_app.task(name="app.tasks.market.refresh_all_prices")
def refresh_all_prices():
    """每 30 秒刷新价格(P1 阶段接入 watchlist 公司列表)。"""
    return {"status": "ok", "note": "P1: will refresh watchlist prices"}


@celery_app.task(name="app.tasks.market.refresh_price")
def refresh_price(ticker: str):
    from app.services import company_service
    return company_service.get_market(ticker, force_refresh=True)
