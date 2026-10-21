"""X (Twitter) 讨论监控相关实体。"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.database.types import JSONBType, UUIDType


class XAuthor(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "x_authors"

    handle: Mapped[str] = mapped_column(String(60), unique=True, index=True, nullable=False)
    name: Mapped[Optional[str]] = mapped_column(String(120))
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    follower_count: Mapped[Optional[int]] = mapped_column(Integer)
    score_category: Mapped[Optional[str]] = mapped_column(String(30))  # company/ceo/analyst/institution/expert/user/anonymous
    source_score: Mapped[Optional[int]] = mapped_column(Integer)  # 0-100 来源可信度评分
    profile_url: Mapped[Optional[str]] = mapped_column(String(500))


class XPost(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "x_posts"
    __table_args__ = (
        # 平台 post_id 唯一,避免重复
        # PostgreSQL 特有唯一约束在迁移中处理
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    post_id: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    author_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUIDType, ForeignKey("x_authors.id"))
    text: Mapped[str] = mapped_column(Text, nullable=False)
    posted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), index=True)
    url: Mapped[Optional[str]] = mapped_column(String(500))
    like_count: Mapped[Optional[int]] = mapped_column(Integer)
    retweet_count: Mapped[Optional[int]] = mapped_column(Integer)
    topic: Mapped[Optional[str]] = mapped_column(String(40))  # 见 17 类分类
    sentiment: Mapped[Optional[str]] = mapped_column(String(10))  # positive/neutral/negative
    ai_summary: Mapped[Optional[str]] = mapped_column(Text)
    dcf_impact: Mapped[Optional[dict]] = mapped_column(JSONBType)  # AI 建议的 DCF 影响(须 Apply)
    source_score: Mapped[Optional[int]] = mapped_column(Integer)
    lang: Mapped[Optional[str]] = mapped_column(String(10))

    author = relationship("XAuthor")


class XTopic(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "x_topics"

    company_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    topic: Mapped[str] = mapped_column(String(40), nullable=False)
    period: Mapped[str] = mapped_column(String(10), nullable=False)  # 1h/6h/24h/7d
    post_count: Mapped[int] = mapped_column(Integer, default=0)
    sentiment_dist: Mapped[Optional[dict]] = mapped_column(JSONBType)  # {positive,neutral,negative}


class XEvent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "x_events"

    company_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)  # earnings/guidance/product_launch/...
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text)
    materiality: Mapped[str] = mapped_column(String(10), default="low")  # high/medium/low
    detected_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    related_post_ids: Mapped[Optional[list]] = mapped_column(JSONBType)


class XInsight(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "x_insights"

    company_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    period: Mapped[str] = mapped_column(String(10), nullable=False)  # 1h/6h/24h/7d
    sentiment_summary: Mapped[Optional[dict]] = mapped_column(JSONBType)  # {positive,neutral,negative}
    top_topics: Mapped[Optional[list]] = mapped_column(JSONBType)
    what_changed: Mapped[Optional[str]] = mapped_column(Text)
    narrative_vs_reality: Mapped[Optional[str]] = mapped_column(Text)  # X叙事 vs 财务现实
    generated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
