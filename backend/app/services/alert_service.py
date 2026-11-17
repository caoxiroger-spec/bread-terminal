"""价格预警:评估、落库、触发事件。

页面轮询(/alerts/check)、进程内后台线程(workbook_monitor)和 Celery 任务都调用同一个
check_all(),保证口径一致。触发事件写入 alert_events,供顶栏通知轮询。
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi.encoders import jsonable_encoder
from sqlalchemy import Column, Integer, JSON, Table, insert, select
from sqlalchemy.orm import Session

from app.models import Alert, Company, User
from app.services import company_service
from app.services.market_quote import quote_error
from app.services import workbook_workspace as workspace

log = logging.getLogger(__name__)
DEFAULT_EMAIL = "demo@local"

events = Table("alert_events", workspace.metadata,
               Column("id", Integer, primary_key=True, autoincrement=True), Column("payload", JSON))


def demo_user(db: Session) -> User:
    user = db.scalar(select(User).where(User.email == DEFAULT_EMAIL))
    if user:
        return user
    user = User(email=DEFAULT_EMAIL, password_hash="demo", display_name="Demo User", settings={})
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def evaluate(alert: Alert, company: Company) -> Dict[str, Any]:
    """仅用可核验行情评估;不可用时暂停判断,由 check_all 保留上次有效状态。"""
    try:
        market = company_service.get_market(company.ticker)
        error = quote_error(market)
    except Exception:
        log.exception("Alert quote retrieval failed for %s", company.ticker)
        market = {}
        error = "行情获取失败，暂停价格预警"
    current: Optional[float] = market.get("price") if error is None else None
    operator = (alert.condition or {}).get("operator")
    value = (alert.condition or {}).get("value")
    triggered = False
    if alert.is_active and current is not None and value is not None:
        triggered = current >= float(value) if operator == "GTE" else current <= float(value) if operator == "LTE" else False
    return {
        "id": str(alert.id), "ticker": company.ticker,
        "condition": "above" if operator == "GTE" else "below",
        "target": float(value) if value is not None else 0.0,
        "note": alert.message, "current_price": current, "triggered": triggered,
        "created_at": alert.created_at, "quote_currency": market.get("currency"),
        "quote_valid": error is None, "quote_error": error,
        "quote_time": market.get("market_time") or market.get("timestamp"),
    }


def check_all(db: Session, record_events: bool = True) -> List[Dict[str, Any]]:
    """评估全部预警,把触发时间写回;由未触发变为触发时记录一条事件。"""
    user = demo_user(db)
    rows = (db.query(Alert, Company).outerjoin(Company, Alert.company_id == Company.id)
            .filter(Alert.user_id == user.id, Alert.is_active.is_(True)).order_by(Alert.created_at.desc()).all())
    items: List[Dict[str, Any]] = []
    fired: List[Dict[str, Any]] = []
    dirty = False
    now = datetime.now(timezone.utc)
    for alert, company in rows:
        if company is None:
            continue
        item = evaluate(alert, company)
        items.append(item)
        if not item["quote_valid"]:
            continue  # 中断不是价格回落,不能重置触发状态
        if item["triggered"] and alert.triggered_at is None:
            alert.triggered_at = now
            dirty = True
            fired.append({**item, "created_at": None, "triggered_at": now.isoformat()})
        elif not item["triggered"] and alert.triggered_at is not None:
            alert.triggered_at = None
            dirty = True
    if dirty:
        db.commit()
    if fired and record_events:
        workspace._tables()
        with workspace.engine.begin() as connection:
            for payload in fired:
                connection.execute(insert(events).values(payload=jsonable_encoder(payload)))
    return items


def recent_events(limit: int = 100) -> List[Dict[str, Any]]:
    workspace._tables()
    with workspace.engine.connect() as connection:
        return [{"id": row.id, **row.payload}
                for row in connection.execute(select(events).order_by(events.c.id.desc()).limit(limit))]


def run_cycle() -> int:
    """后台一轮检查;返回评估的预警数。异常只记日志,不中断监控线程。"""
    from app.database.session import SessionLocal

    db = SessionLocal()
    try:
        return len(check_all(db))
    except Exception:
        log.exception("Alert check cycle failed")
        return 0
    finally:
        db.close()

