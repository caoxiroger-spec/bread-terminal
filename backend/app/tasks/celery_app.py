"""Celery 应用与定时任务定义。

Only tasks with a real, safe implementation are registered on the beat
schedule. The market, financials, X-monitor, and daily DCF modules still
expose callable placeholders, but those entries were idle no-ops (they
returned a "P1" or "not_configured" note without touching watchlist data
or calling a provider). Scheduling them implied work that never ran.

They are left unscheduled on purpose: wiring them would need either
writes to official workbooks / repo data/*.json or a new paid-model /
provider job, which this work package does not add.
"""
from __future__ import annotations

from celery import Celery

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

# Keep only alert evaluation. Do not re-add refresh-prices-30s,
# refresh-x-1min, ai-analyze-x-1h, update-financials-daily, or
# recalc-dcf-daily until those tasks have a safe, non-placeholder body.
celery_app.conf.beat_schedule = {
    "check-price-alerts-1min": {
        "task": "app.tasks.alerts.check_all",
        "schedule": 60.0,
    },
}

# 导入任务模块以注册任务
from app.tasks import alerts, dcf, financials, market, seed, x_monitor  # noqa: E402,F401
