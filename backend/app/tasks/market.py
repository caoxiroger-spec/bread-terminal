"""后台任务:价格刷新。"""
from __future__ import annotations

from app.tasks.celery_app import celery_app


@celery_app.task(name="app.tasks.market.refresh_all_prices")
def refresh_all_prices():
    """Placeholder. Not on beat_schedule until a safe watchlist refresh exists."""
    return {"status": "idle", "note": "P1: will refresh watchlist prices"}


@celery_app.task(name="app.tasks.market.refresh_price")
def refresh_price(ticker: str):
    from app.services import company_service
    return company_service.get_market(ticker, force_refresh=True)
