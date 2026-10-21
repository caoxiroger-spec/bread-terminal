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
from app.services import company_service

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
    market = company_service.get_market(company.ticker)
    current = market.get("price")
    triggered = False
    if current is not None and row.condition:
        cond = row.condition.get("operator")
        value = row.condition.get("value")
        if cond == "GTE":
            triggered = current >= float(value)
        elif cond == "LTE":
            triggered = current <= float(value)
    return AlertItem(
        id=str(row.id),
        ticker=company.ticker,
        condition="above" if row.condition and row.condition.get("operator") == "GTE" else "below",
        target=float(row.condition.get("value")) if row.condition and row.condition.get("value") is not None else 0.0,
        note=row.message,
        current_price=current,
        triggered=triggered,
        created_at=row.created_at,
    )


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
    """刷新所有预警的触发状态,并将触发时间写回数据库。"""
    user = _get_demo_user(db)
    rows = (
        db.query(Alert, Company)
        .outerjoin(Company, Alert.company_id == Company.id)
        .filter(Alert.user_id == user.id)
        .order_by(Alert.created_at.desc())
        .all()
    )
    items: List[AlertItem] = []
    dirty = False
    now = datetime.now(timezone.utc)
    for alert, company in rows:
        if company is None:
            continue
        item = _serialize_alert(db, alert, company)
        items.append(item)
        should_trigger = item.triggered
        if should_trigger and alert.triggered_at is None:
            alert.triggered_at = now
            dirty = True
        elif not should_trigger and alert.triggered_at is not None:
            alert.triggered_at = None
            dirty = True
    if dirty:
        db.commit()
    return items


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
