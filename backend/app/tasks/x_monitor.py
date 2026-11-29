"""后台任务:X 监控轮询与 AI 分析(P3 阶段完整实现)。"""
from __future__ import annotations

from app.tasks.celery_app import celery_app


@celery_app.task(name="app.tasks.x_monitor.poll_all")
def poll_all():
    """Placeholder. Not on beat_schedule; does not call X or paid models."""
    return {"status": "not_configured", "message": "X Provider Not Configured"}


@celery_app.task(name="app.tasks.x_monitor.ai_analyze_all")
def ai_analyze_all():
    """Placeholder. Not on beat_schedule; does not call paid models."""
    return {"status": "not_configured", "message": "X Provider Not Configured"}


@celery_app.task(name="app.tasks.x_monitor.poll_one")
def poll_one(ticker: str):
    return {"status": "not_configured", "ticker": ticker, "message": "X Provider Not Configured"}
