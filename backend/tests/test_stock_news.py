from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from xml.sax.saxutils import escape

import pytest

from app.services import stock_news_service as news


NOW = datetime(2026, 9, 9, 10, tzinfo=timezone.utc)


def feed(items):
    return '<rss><channel>' + ''.join(
        '<item>' + ''.join(f'<{key}>{escape(str(value))}</{key}>' for key, value in item.items()) + '</item>'
        for item in items) + '</channel></rss>'


def item(title='NVIDIA revenue guidance rises - Reuters', days=1, **kwargs):
    return {'title': title, 'link': 'https://example.com/story', 'source': 'Reuters',
            'pubDate': format_datetime(NOW - timedelta(days=days)),
            'description': '<p>NVIDIA revenue increased 20%. Management expects $10 billion next quarter.</p>', **kwargs}


@pytest.fixture(autouse=True)
def isolated_cache(monkeypatch):
    storage = {}
    monkeypatch.setattr(news.cache, 'get', lambda key: storage.get(key))
    monkeypatch.setattr(news.cache, 'set', lambda key, value, ttl: storage.__setitem__(key, value))
    monkeypatch.setattr(news.cache, 'delete', lambda key: storage.pop(key, None))
    def get_or_set(key, ttl, fn):
        if key not in storage:
            storage[key] = fn()
        return storage[key]
    monkeypatch.setattr(news.cache, 'get_or_set', get_or_set)
    return storage


def test_filters_dates_company_and_unsafe_links():
    rows = [item(), item(days=8), item(days=-1), item(pubDate='invalid'),
            item(title='Microsoft earnings', description='Microsoft revenue'),
            item(link='javascript:alert(1)')]
    result = news.parse_feed(feed(rows), 'Yahoo Finance', 'NVDA', NOW, 7)
    assert len(result) == 1
    assert result[0]['title'] == 'NVIDIA revenue guidance rises'
    assert '<p>' not in result[0]['description']


def test_summary_preserves_numbers_and_discloses_evidence():
    parsed = news.parse_feed(feed([item()]), 'Yahoo Finance', 'NVDA', NOW, 7)[0]
    result = news._summarize(parsed)
    assert result['summary_basis'] == 'feed_excerpt'
    assert result['key_points'] == ['NVIDIA revenue increased 20%.', 'Management expects $10 billion next quarter.']
    assert result['importance'] == 'high'
    assert '收入增长' in result['valuation_topics']
    google = news.parse_feed(feed([item()]), 'Google News 中文', 'NVDA', NOW, 7)[0]
    assert news._summarize(google)['summary_basis'] == 'headline'
    assert news._summarize(google)['summary'] == google['title']


def test_script_text_and_invalid_ticker():
    assert news.plain_text('<script>bad()</script><b>Sales</b> &amp; profit') == 'Sales & profit'
    assert news.normalized_ticker(' brk_b ') == 'BRK.B'
    with pytest.raises(ValueError):
        news.get_stock_news('../../private')
    with pytest.raises(ValueError):
        news.get_stock_news('NVDA', days=999)


def test_cache_limit_does_not_truncate_future_requests(monkeypatch):
    calls = []
    article = news._summarize(news.parse_feed(feed([item()]), 'Yahoo Finance', 'NVDA', NOW, 7)[0])
    def load(ticker, days):
        calls.append((ticker, days))
        return {'articles': [{**article, 'id': str(n)} for n in range(10)]}
    monkeypatch.setattr(news, '_load', load)
    assert len(news.get_stock_news('NVDA', limit=2)['articles']) == 2
    assert len(news.get_stock_news('NVDA', limit=8)['articles']) == 8
    news.get_stock_news('NVDA', days=30)
    news.get_stock_news('NVDA', refresh=True)
    assert calls == [('NVDA', 7), ('NVDA', 30), ('NVDA', 7)]


def test_load_sorts_deduplicates_and_keeps_last_good(monkeypatch):
    now = datetime.now(timezone.utc)
    old = {'title': 'NVIDIA earnings report', 'url': 'https://example.com/old', 'source': 'A',
           'published_at': (now - timedelta(days=2)).isoformat(), 'description': ''}
    new = {**old, 'title': 'NVIDIA new guidance', 'url': 'https://example.com/new',
           'published_at': (now - timedelta(hours=2)).isoformat()}
    monkeypatch.setattr(news, '_fetch_feed', lambda name, *args: ([old, new, dict(new)], {'name': name, 'status': 'ok', 'count': 3}))
    first = news.get_stock_news('NVDA')
    assert [a['title'] for a in first['articles']] == [new['title'], old['title']]
    assert first['stale'] is False
    monkeypatch.setattr(news, '_fetch_feed', lambda name, *args: ([], {'name': name, 'status': 'error', 'count': 0}))
    fallback = news.get_stock_news('NVDA', refresh=True)
    assert fallback['stale'] is True
    assert fallback['retrieved_at'] == first['retrieved_at']
    assert fallback['articles'] == first['articles']


def test_api_validation(monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    monkeypatch.setattr(news, '_load', lambda ticker, days: {'ticker': ticker, 'articles': []})
    with TestClient(app) as client:
        assert client.get('/api/company/NVDA/news').status_code == 200
        assert client.get('/api/company/NVDA/news?days=14').status_code == 422
        assert client.get('/api/company/NVDA/news?limit=1000').status_code == 422
