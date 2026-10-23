"""后台任务:价格预警检查(Docker/Celery 部署);与进程内线程共用 alert_service.check_all。"""
from __future__ import annotations

from app.tasks.celery_app import celery_app


@celery_app.task(name="app.tasks.alerts.check_all")
def check_all():
    from app.services import alert_service

    return {"status": "ok", "evaluated": alert_service.run_cycle()}
