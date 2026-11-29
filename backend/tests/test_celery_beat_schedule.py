"""Beat schedule must not pretend idle placeholders are running jobs."""
from __future__ import annotations

from app.tasks.celery_app import celery_app


def test_beat_schedule_only_includes_implemented_alert_task():
    scheduled = {entry["task"] for entry in celery_app.conf.beat_schedule.values()}
    assert scheduled == {"app.tasks.alerts.check_all"}
    idle = {
        "app.tasks.market.refresh_all_prices",
        "app.tasks.financials.update_all",
        "app.tasks.x_monitor.poll_all",
        "app.tasks.x_monitor.ai_analyze_all",
        "app.tasks.dcf.recalc_all",
    }
    assert scheduled.isdisjoint(idle)
