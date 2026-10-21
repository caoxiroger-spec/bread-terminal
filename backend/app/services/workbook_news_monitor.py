"""Deduplicated material-news review events, separate from price signals."""
from datetime import datetime, timedelta, timezone
from sqlalchemy import Table, Column, String, Integer, JSON, UniqueConstraint, select, insert
from sqlalchemy.exc import IntegrityError
from app.services import workbook_workspace as workspace, stock_news_service

events = Table("workbook_news_events", workspace.metadata, Column("id", Integer, primary_key=True), Column("ticker", String(24)),
               Column("article_id", String(100)), Column("payload", JSON), UniqueConstraint("ticker", "article_id"))


def scan(ticker):
    workspace._tables()
    data = stock_news_service.get_stock_news(ticker, days=7, limit=30)
    threshold = datetime.now(timezone.utc) - timedelta(days=2)
    for article in data.get("articles", []):
        if article.get("importance") != "high":
            continue
        try:
            published = datetime.fromisoformat(article["published_at"].replace("Z", "+00:00"))
            if published.tzinfo is None:
                continue
        except (ValueError, TypeError, KeyError):
            continue
        if published < threshold or published > datetime.now(timezone.utc):
            continue
        payload = {key: article.get(key) for key in ("title", "url", "source", "published_at", "summary", "summary_basis", "valuation_topics", "review_note")}
        payload.update(ticker=ticker, event_type="material_news_review", detected_at=datetime.now(timezone.utc).isoformat())
        try:
            with workspace.engine.begin() as connection:
                connection.execute(insert(events).values(ticker=ticker, article_id=article["id"], payload=payload))
        except IntegrityError:
            pass


def recent():
    workspace._tables()
    with workspace.engine.connect() as connection:
        return [{"id": row.id, **row.payload} for row in connection.execute(select(events).order_by(events.c.id.desc()).limit(100))]
