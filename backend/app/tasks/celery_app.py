"""Celery 应用与定时任务定义。

后台任务调度:
  - 每 30s: 刷新价格
  - 每 1min: 刷新 X
  - 每小时: AI 重新分析 X
  - 每天:   更新财务数据、重新计算 DCF
"""
from __future__ import annotations

from celery import Celery
from celery.schedules import crontab

from app.config import settings

celery_app = Celery(
    "dcf_research",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
)

celery_app.conf.beat_schedule = {
    "refresh-prices-30s": {
        "task": "app.tasks.market.refresh_all_prices",
        "schedule": 30.0,
    },
    "refresh-x-1min": {
        "task": "app.tasks.x_monitor.poll_all",
        "schedule": 60.0,
    },
    "ai-analyze-x-1h": {
        "task": "app.tasks.x_monitor.ai_analyze_all",
        "schedule": crontab(minute=0),
    },
    "update-financials-daily": {
        "task": "app.tasks.financials.update_all",
        "schedule": crontab(hour=6, minute=0),
    },
    "recalc-dcf-daily": {
        "task": "app.tasks.dcf.recalc_all",
        "schedule": crontab(hour=6, minute=30),
    },
    "check-price-alerts-1min": {
        "task": "app.tasks.alerts.check_all",
        "schedule": 60.0,
    },
}

# 导入任务模块以注册任务
from app.tasks import alerts, dcf, financials, market, x_monitor, seed  # noqa: E402,F401
