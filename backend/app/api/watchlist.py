"""自选股 API。"""
from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import Company, User, Watchlist
from app.services import company_service

router = APIRouter(prefix="/watchlist", tags=["watchlist"])

DEFAULT_EMAIL = "demo@local"


class WatchlistItem(BaseModel):
    ticker: str
    name: str
    exchange: Optional[str] = None
    sector: Optional[str] = None
    industry: Optional[str] = None
    sort_order: int = 0


class WatchlistUpsertRequest(BaseModel):
    ticker: str = Field(..., min_length=1)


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


@router.get("", response_model=List[WatchlistItem])
def list_watchlist(db: Session = Depends(get_db)):
    user = _get_demo_user(db)
    items = (
        db.query(Watchlist, Company)
        .join(Company, Watchlist.company_id == Company.id)
        .filter(Watchlist.user_id == user.id)
        .order_by(Watchlist.sort_order.asc(), Watchlist.created_at.asc())
        .all()
    )
    return [
        WatchlistItem(
            ticker=company.ticker,
            name=company.name,
            exchange=company.exchange,
            sector=company.sector,
            industry=company.industry,
            sort_order=watch.sort_order,
        )
        for watch, company in items
    ]


@router.post("", response_model=WatchlistItem)
def add_watchlist_item(req: WatchlistUpsertRequest, db: Session = Depends(get_db)):
    user = _get_demo_user(db)
    company = _get_or_create_company(db, req.ticker)
    exists = db.scalar(
        select(Watchlist).where(Watchlist.user_id == user.id, Watchlist.company_id == company.id)
    )
    if exists:
        return WatchlistItem(
            ticker=company.ticker,
            name=company.name,
            exchange=company.exchange,
            sector=company.sector,
            industry=company.industry,
            sort_order=exists.sort_order,
        )
    max_order = db.query(Watchlist.sort_order).filter(Watchlist.user_id == user.id).order_by(Watchlist.sort_order.desc()).first()
    next_order = (max_order[0] if max_order and max_order[0] is not None else -1) + 1
    watch = Watchlist(user_id=user.id, company_id=company.id, sort_order=next_order)
    db.add(watch)
    db.commit()
    return WatchlistItem(
        ticker=company.ticker,
        name=company.name,
        exchange=company.exchange,
        sector=company.sector,
        industry=company.industry,
        sort_order=next_order,
    )


@router.delete("/{ticker}")
def remove_watchlist_item(ticker: str, db: Session = Depends(get_db)):
    user = _get_demo_user(db)
    company = db.scalar(select(Company).where(Company.ticker == company_service.normalize_ticker(ticker)))
    if not company:
        raise HTTPException(status_code=404, detail="ticker not found")
    watch = db.scalar(
        select(Watchlist).where(Watchlist.user_id == user.id, Watchlist.company_id == company.id)
    )
    if not watch:
        raise HTTPException(status_code=404, detail="watchlist item not found")
    db.delete(watch)
    db.commit()
    return {"status": "ok"}
