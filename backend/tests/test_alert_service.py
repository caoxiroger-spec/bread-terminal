"""价格预警:页面、后台线程与 Celery 共用一套评估;触发瞬间记录事件,行情缺失不猜价格。"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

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


def _quote(price=250.0, **overrides):
    return {"price": price, "currency": "USD", "data_available": True,
            "is_demo": False, "market_time": datetime.now(timezone.utc).isoformat(), **overrides}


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
    monkeypatch.setattr(alert_service.company_service, "get_market", lambda ticker, **_: _quote(prices.get(ticker)))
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
    monkeypatch.setattr(alert_service.company_service, "get_market", lambda ticker, **_: _quote(1.0))
    _create(alert_db, "TSLA", "LTE", 5.0)
    assert alert_service.run_cycle() == 1
    monkeypatch.setattr(alert_service, "check_all", lambda db, record_events=True: (_ for _ in ()).throw(RuntimeError("boom")))
    assert alert_service.run_cycle() == 0



INVALID_QUOTES = [
    pytest.param({"is_demo": True}, id="mock"),
    pytest.param({"data_available": False}, id="unavailable"),
    pytest.param({"data_available": None}, id="availability-missing"),
    pytest.param({"market_time": (datetime.now(timezone.utc) - timedelta(days=6)).isoformat()}, id="stale"),
    pytest.param({"market_time": None}, id="time-missing"),
    pytest.param({"market_time": None, "timestamp": datetime.now(timezone.utc).isoformat(), "last_updated": datetime.now(timezone.utc).isoformat()}, id="fetch-time-is-not-quote-time"),
    pytest.param({"market_time": "not-a-date"}, id="time-malformed"),
    pytest.param({"market_time": datetime.now().isoformat()}, id="time-naive"),
    pytest.param({"market_time": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()}, id="future"),
    pytest.param({"price": None}, id="price-missing"),
    pytest.param({"price": float("nan")}, id="nan"),
    pytest.param({"price": float("inf")}, id="infinity"),
    pytest.param({"price": True}, id="boolean"),
    pytest.param({"price": 0}, id="zero"),
    pytest.param({"price": -1}, id="negative"),
    pytest.param({"price": "250"}, id="string"),
]


@pytest.mark.parametrize("overrides", INVALID_QUOTES)
@pytest.mark.parametrize("operator,target", [("GTE", 240), ("LTE", 260)])
def test_invalid_quote_never_fires(alert_db, monkeypatch, overrides, operator, target):
    monkeypatch.setattr(alert_service.company_service, "get_market", lambda *_: _quote(**overrides))
    alert = _create(alert_db, "NVDA", operator, target)
    item = alert_service.check_all(alert_db)[0]
    assert item["current_price"] is None
    assert item["triggered"] is False
    alert_db.refresh(alert)
    assert alert.triggered_at is None
    assert alert_service.recent_events() == []


@pytest.mark.parametrize("overrides", INVALID_QUOTES)
@pytest.mark.parametrize("operator,hit,clear", [("GTE", 250, 230), ("LTE", 230, 250)])
def test_interruption_preserves_state_and_recrossing_rearms(alert_db, monkeypatch, overrides, operator, hit, clear):
    market = _quote(hit)
    monkeypatch.setattr(alert_service.company_service, "get_market", lambda *_: market)
    alert = _create(alert_db, "NVDA", operator, 240)
    alert_service.check_all(alert_db)
    alert_db.refresh(alert)
    triggered_at = alert.triggered_at
    assert triggered_at is not None
    assert len(alert_service.recent_events()) == 1
    market = _quote(hit, **overrides) if "price" not in overrides else _quote(**overrides)
    alert_service.check_all(alert_db)
    alert_db.refresh(alert)
    assert alert.triggered_at == triggered_at
    market = _quote(hit)
    alert_service.check_all(alert_db)
    assert len(alert_service.recent_events()) == 1
    market = _quote(clear)
    alert_service.check_all(alert_db)
    alert_db.refresh(alert)
    assert alert.triggered_at is None
    market = _quote(hit)
    alert_service.check_all(alert_db)
    alert_service.check_all(alert_db)
    assert len(alert_service.recent_events()) == 2


@pytest.mark.parametrize("previously_triggered", [False, True])
def test_inactive_alert_is_not_evaluated(alert_db, monkeypatch, previously_triggered):
    alert = _create(alert_db, "NVDA", "GTE", 240)
    alert.is_active = False
    alert.triggered_at = datetime.now(timezone.utc) if previously_triggered else None
    alert_db.commit()
    alert_db.refresh(alert)
    previous = alert.triggered_at
    def unexpected_quote(*_):
        pytest.fail("inactive alert fetched a quote")
    monkeypatch.setattr(alert_service.company_service, "get_market", unexpected_quote)
    assert alert_service.check_all(alert_db) == []
    alert_db.refresh(alert)
    assert alert.triggered_at == previous
    assert alert_service.recent_events() == []


def test_provider_exception_preserves_trigger_state(alert_db, monkeypatch):
    monkeypatch.setattr(alert_service.company_service, "get_market", lambda *_: _quote())
    alert = _create(alert_db, "NVDA", "GTE", 240)
    alert_service.check_all(alert_db)
    alert_db.refresh(alert)
    previous = alert.triggered_at
    def fail(*_):
        raise RuntimeError("provider offline")
    monkeypatch.setattr(alert_service.company_service, "get_market", fail)
    assert alert_service.check_all(alert_db)[0]["current_price"] is None
    alert_db.refresh(alert)
    assert alert.triggered_at == previous
    monkeypatch.setattr(alert_service.company_service, "get_market", lambda *_: _quote())
    alert_service.check_all(alert_db)
    assert len(alert_service.recent_events()) == 1


@pytest.mark.parametrize("overrides", INVALID_QUOTES)
def test_workbook_monitor_uses_same_quote_validation(monkeypatch, overrides):
    from app.services import workbook_monitor
    monkeypatch.setattr(alert_service.company_service, "get_market", lambda *_: _quote(**overrides))
    result = workbook_monitor.quote("NVDA", "USD")
    assert result["valuation_price"] is None
    assert result["quote_error"]


@pytest.mark.parametrize("timestamp", [
    datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    datetime.now(timezone.utc),
    (datetime.now(timezone.utc) - timedelta(days=4)).isoformat(),
])
def test_verifiable_quote_formats_and_weekend_allowance(alert_db, monkeypatch, timestamp):
    monkeypatch.setattr(alert_service.company_service, "get_market", lambda *_: _quote(market_time=timestamp))
    _create(alert_db, "NVDA", "GTE", 240)
    assert alert_service.check_all(alert_db)[0]["triggered"] is True
    assert len(alert_service.recent_events()) == 1
