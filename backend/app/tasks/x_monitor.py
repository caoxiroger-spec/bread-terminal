"""后台任务:X 监控轮询与 AI 分析(P3 阶段完整实现)。"""
from __future__ import annotations

from app.tasks.celery_app import celery_app


@celery_app.task(name="app.tasks.x_monitor.poll_all")
def poll_all():
    """每 1 分钟轮询 X。当前未配置时返回 Not Configured。"""
    return {"status": "not_configured", "message": "X Provider Not Configured"}


@celery_app.task(name="app.tasks.x_monitor.ai_analyze_all")
def ai_analyze_all():
    """每小时 AI 重新分析 X。"""
    return {"status": "not_configured", "message": "X Provider Not Configured"}


@celery_app.task(name="app.tasks.x_monitor.poll_one")
def poll_one(ticker: str):
    return {"status": "not_configured", "ticker": ticker, "message": "X Provider Not Configured"}
