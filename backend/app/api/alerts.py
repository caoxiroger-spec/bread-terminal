"""预警 API。"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import Alert, Company, User
from app.services import alert_service, company_service

router = APIRouter(prefix="/alerts", tags=["alerts"])

DEFAULT_EMAIL = "demo@local"


class AlertItem(BaseModel):
    id: str
    ticker: str
    condition: str
    target: float
    note: Optional[str] = None
    current_price: Optional[float] = None
    triggered: bool = False
    created_at: Optional[datetime] = None


class AlertCreateRequest(BaseModel):
    ticker: str = Field(..., min_length=1)
    condition: str = Field(..., pattern="^(above|below)$")
    target: float
    note: Optional[str] = None


def _get_demo_user(db: Session) -> User:
    user = db.scalar(select(User).where(User.email == DEFAULT_EMAIL))
    if user:
        return user
    user = User(email=DEFAULT_EMAIL, password_hash="demo", display_name="Demo User", settings={})
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _get_or_create_company(db: Session, ticker: str) -> Company:
    normalized = company_service.normalize_ticker(ticker)
    company = db.scalar(select(Company).where(Company.ticker == normalized))
    if company:
        return company
    profile = company_service.get_profile(normalized)
    company = Company(
        ticker=normalized,
        name=profile.get("name") or normalized,
        exchange=profile.get("exchange"),
        currency=profile.get("currency") or "USD",
        sector=profile.get("sector"),
        industry=profile.get("industry"),
        country=profile.get("country"),
        description=profile.get("description"),
        website=profile.get("website"),
    )
    db.add(company)
    db.commit()
    db.refresh(company)
    return company


def _serialize_alert(db: Session, row: Alert, company: Company) -> AlertItem:
    return AlertItem(**{key: value for key, value in alert_service.evaluate(row, company).items() if key in AlertItem.model_fields})


@router.get("", response_model=List[AlertItem])
def list_alerts(db: Session = Depends(get_db)):
    user = _get_demo_user(db)
    rows = (
        db.query(Alert, Company)
        .outerjoin(Company, Alert.company_id == Company.id)
        .filter(Alert.user_id == user.id)
        .order_by(Alert.created_at.desc())
        .all()
    )
    items: List[AlertItem] = []
    for alert, company in rows:
        if company is None:
            continue
        items.append(_serialize_alert(db, alert, company))
    return items


@router.post("/check", response_model=List[AlertItem])
def check_alerts(db: Session = Depends(get_db)):
    """刷新所有预警的触发状态并写回触发时间;后台线程与 Celery 任务走同一逻辑。"""
    return [AlertItem(**{key: value for key, value in item.items() if key in AlertItem.model_fields})
            for item in alert_service.check_all(db)]


@router.get("/events")
def alert_events():
    """最近的触发事件(由未触发变为触发时记录),供顶栏通知轮询。"""
    return alert_service.recent_events()


@router.post("", response_model=AlertItem)
def create_alert(req: AlertCreateRequest, db: Session = Depends(get_db)):
    user = _get_demo_user(db)
    company = _get_or_create_company(db, req.ticker)
    condition = {"operator": "GTE" if req.condition == "above" else "LTE", "value": req.target}
    alert = Alert(
        user_id=user.id,
        company_id=company.id,
        alert_type="price",
        condition=condition,
        message=req.note,
        is_active=True,
        triggered_at=None,
    )
    db.add(alert)
    db.commit()
    db.refresh(alert)
    return _serialize_alert(db, alert, company)


@router.delete("/{alert_id}")
def delete_alert(alert_id: str, db: Session = Depends(get_db)):
    user = _get_demo_user(db)
    row = db.scalar(select(Alert).where(Alert.id == alert_id, Alert.user_id == user.id))
    if not row:
        raise HTTPException(status_code=404, detail="alert not found")
    db.delete(row)
    db.commit()
    return {"status": "ok"}
