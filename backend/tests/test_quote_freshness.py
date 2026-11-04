"""Deterministic boundaries, historical cache, and recovery regressions."""
from datetime import datetime, timedelta, timezone
import pytest
from app.services.market_quote import quote_error
from tests.test_alert_service import _create, _quote, alert_db
from app.services import alert_service, workbook_monitor

NOW = datetime(2026, 11, 4, 16, tzinfo=timezone.utc)

@pytest.mark.parametrize('seconds,valid', [
    (0, True), (86399, True), (86400, True), (86400.001, False),
    (2 * 86400, False), (4 * 86400, False), (5 * 86400, False),
    (-60, True), (-60.001, False), (-299, False),
])
def test_exact_age_and_clock_boundaries(seconds, valid):
    assert (quote_error(_quote(market_time=NOW - timedelta(seconds=seconds)), now=NOW) is None) == valid

@pytest.mark.parametrize('now,close', [
    ('2026-11-01T17:00:00+00:00', '2026-10-30T20:00:00+00:00'),
    ('2026-12-25T18:00:00+00:00', '2026-12-24T18:00:00+00:00'),
    ('2026-12-25T18:00:01+00:00', '2026-12-24T18:00:00+00:00'),
])
def test_weekend_dst_and_holiday_have_no_implicit_exemption(now, close):
    current, timestamp = datetime.fromisoformat(now), datetime.fromisoformat(close)
    expected = (current-timestamp).total_seconds() <= 86400
    assert (quote_error(_quote(market_time=timestamp), now=current) is None) == expected

@pytest.mark.parametrize('override', [
    {'source': {'provider': 'mock'}, 'is_demo': False},
    {'data_available': 'true'}, {'data_available': 1},
])
def test_mock_source_and_non_boolean_availability(override):
    assert quote_error(_quote(**override))

@pytest.mark.parametrize('operator,hit,clear', [('GTE',250,230), ('LTE',230,250)])
def test_old_cache_cannot_fire_or_rearm_and_recovery_does_not_duplicate(alert_db, monkeypatch, operator, hit, clear):
    def old(price):
        return _quote(price, market_time=(datetime.now(timezone.utc)-timedelta(days=2)).isoformat(), last_updated=datetime.now(timezone.utc).isoformat())
    market = old(hit)
    monkeypatch.setattr(alert_service.company_service, 'get_market', lambda *_: market)
    alert = _create(alert_db, 'NVDA', operator, 240)
    assert not alert_service.check_all(alert_db)[0]['quote_valid']
    assert workbook_monitor.quote('NVDA', 'USD')['valuation_price'] is None
    assert alert_service.recent_events() == []
    market = _quote(hit)
    alert_service.check_all(alert_db)
    assert len(alert_service.recent_events()) == 1
    market = old(clear)
    alert_service.check_all(alert_db)
    alert_db.refresh(alert)
    assert alert.triggered_at is not None
    market = _quote(hit)
    alert_service.check_all(alert_db)
    assert len(alert_service.recent_events()) == 1
    market = _quote(clear)
    alert_service.check_all(alert_db)
    market = _quote(hit)
    alert_service.check_all(alert_db)
    assert len(alert_service.recent_events()) == 2
