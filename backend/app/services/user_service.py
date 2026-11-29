"""Shared get-or-create helpers for the local demo user and company rows."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Company, User
from app.services import company_service

DEFAULT_EMAIL = "demo@local"


def get_or_create_demo_user(db: Session) -> User:
    user = db.scalar(select(User).where(User.email == DEFAULT_EMAIL))
    if user:
        return user
    user = User(
        email=DEFAULT_EMAIL,
        password_hash="demo",
        display_name="Demo User",
        settings={},
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        user = db.scalar(select(User).where(User.email == DEFAULT_EMAIL))
        if user is None:
            raise
        return user
    db.refresh(user)
    return user


def get_or_create_company(db: Session, ticker: str) -> Company:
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
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        company = db.scalar(select(Company).where(Company.ticker == normalized))
        if company is None:
            raise
        return company
    db.refresh(company)
    return company
