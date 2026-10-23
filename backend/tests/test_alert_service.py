"""价格预警:页面、后台线程与 Celery 共用一套评估;触发瞬间记录事件,行情缺失不猜价格。"""
from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.services import alert_service, workbook_workspace as workspace


@pytest.fixture
def alert_db(tmp_path, monkeypatch):
    from app.database import session as db_session
    from app.database.base import Base
    engine = create_engine(f"sqlite:///{tmp_path / 'alerts.db'}")
    Base.metadata.create_all(engine)
    monkeypatch.setattr(workspace, "engine", engine)
    monkeypatch.setattr(workspace, "_ready", type(workspace._ready)())
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(db_session, "SessionLocal", factory)
    db = factory()
    yield db
    db.close()
    engine.dispose()


def _create(db, ticker, operator, value):
    from app.models import Alert, Company
    user = alert_service.demo_user(db)
    company = Company(ticker=ticker, name=ticker, currency="USD")
    db.add(company); db.commit(); db.refresh(company)
    alert = Alert(user_id=user.id, company_id=company.id, alert_type="price", condition={"operator": operator, "value": value}, is_active=True)
    db.add(alert); db.commit(); db.refresh(alert)
    return alert


def test_trigger_transition_records_one_event_and_clears_on_recovery(alert_db, monkeypatch):
    prices = {"NVDA": 250.0}
    monkeypatch.setattr(alert_service.company_service, "get_market", lambda ticker, **_: {"price": prices.get(ticker), "currency": "USD"})
    alert = _create(alert_db, "NVDA", "GTE", 240.0)
    first = alert_service.check_all(alert_db)
    assert first[0]["triggered"] and first[0]["current_price"] == 250.0
    alert_db.refresh(alert); assert alert.triggered_at is not None
    alert_service.check_all(alert_db)  # 持续触发不重复记录
    events = alert_service.recent_events()
    assert len(events) == 1 and events[0]["ticker"] == "NVDA" and events[0]["condition"] == "above"
    prices["NVDA"] = 200.0
    assert not alert_service.check_all(alert_db)[0]["triggered"]
    alert_db.refresh(alert); assert alert.triggered_at is None
    assert len(alert_service.recent_events()) == 1


def test_missing_quote_never_triggers(alert_db, monkeypatch):
    monkeypatch.setattr(alert_service.company_service, "get_market", lambda ticker, **_: {"price": None})
    _create(alert_db, "MSFT", "LTE", 1000.0)
    item = alert_service.check_all(alert_db)[0]
    assert item["current_price"] is None and item["triggered"] is False
    assert alert_service.recent_events() == []


def test_run_cycle_uses_session_factory_and_swallows_errors(alert_db, monkeypatch):
    monkeypatch.setattr(alert_service.company_service, "get_market", lambda ticker, **_: {"price": 1.0})
    _create(alert_db, "TSLA", "LTE", 5.0)
    assert alert_service.run_cycle() == 1
    monkeypatch.setattr(alert_service, "check_all", lambda db, record_events=True: (_ for _ in ()).throw(RuntimeError("boom")))
    assert alert_service.run_cycle() == 0
