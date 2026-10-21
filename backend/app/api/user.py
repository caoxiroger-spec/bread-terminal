"""用户偏好 API."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import User

router = APIRouter(prefix="/user", tags=["user"])

DEFAULT_EMAIL = "demo@local"
DEFAULT_SETTINGS = {
    "default_ticker": "NVDA",
    "currency": "USD",
    "density": "compact",
    "show_change": True,
}


class PreferencesResponse(BaseModel):
    default_ticker: str = "NVDA"
    currency: str = "USD"
    density: str = "compact"
    show_change: bool = True


class PreferencesUpdateRequest(BaseModel):
    default_ticker: Optional[str] = Field(default=None, min_length=1)
    currency: Optional[str] = Field(default=None, min_length=1)
    density: Optional[str] = Field(default=None, min_length=1)
    show_change: Optional[bool] = None


def _get_demo_user(db: Session) -> User:
    user = db.scalar(select(User).where(User.email == DEFAULT_EMAIL))
    if user:
        return user
    user = User(email=DEFAULT_EMAIL, password_hash="demo", display_name="Demo User", settings={})
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _read_preferences(user: User) -> PreferencesResponse:
    settings = dict(DEFAULT_SETTINGS)
    if isinstance(user.settings, dict):
        settings.update({k: v for k, v in user.settings.items() if v is not None})
    return PreferencesResponse(
        default_ticker=str(settings.get("default_ticker") or DEFAULT_SETTINGS["default_ticker"]).upper(),
        currency=str(settings.get("currency") or DEFAULT_SETTINGS["currency"]).upper(),
        density=str(settings.get("density") or DEFAULT_SETTINGS["density"]),
        show_change=bool(settings.get("show_change", DEFAULT_SETTINGS["show_change"])),
    )


@router.get("/preferences", response_model=PreferencesResponse)
def get_preferences(db: Session = Depends(get_db)):
    user = _get_demo_user(db)
    return _read_preferences(user)


@router.put("/preferences", response_model=PreferencesResponse)
def update_preferences(payload: PreferencesUpdateRequest, db: Session = Depends(get_db)):
    user = _get_demo_user(db)
    settings = dict(user.settings or {})
    if payload.default_ticker is not None:
        settings["default_ticker"] = payload.default_ticker.upper()
    if payload.currency is not None:
        settings["currency"] = payload.currency.upper()
    if payload.density is not None:
        settings["density"] = payload.density
    if payload.show_change is not None:
        settings["show_change"] = payload.show_change
    user.settings = settings
    db.add(user)
    db.commit()
    db.refresh(user)
    return _read_preferences(user)
