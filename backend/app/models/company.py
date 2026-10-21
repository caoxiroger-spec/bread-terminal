"""公司、财务、市场、数据来源等核心实体。"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.database.types import JSONBType, UUIDType

# 枚举(P0 以字符串存储,保持简单;正式可用 PG enum)
STATEMENT_TYPES = ("income", "balance", "cashflow")
UNIT_TYPES = ("raw", "thousands", "millions", "billions")


class Company(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "companies"

    ticker: Mapped[str] = mapped_column(String(30), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    exchange: Mapped[Optional[str]] = mapped_column(String(50))
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    sector: Mapped[Optional[str]] = mapped_column(String(100))
    industry: Mapped[Optional[str]] = mapped_column(String(100))
    country: Mapped[Optional[str]] = mapped_column(String(100))
    description: Mapped[Optional[str]] = mapped_column(Text)
    website: Mapped[Optional[str]] = mapped_column(String(255))
    last_updated: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    financials = relationship("Financial", back_populates="company", cascade="all, delete-orphan")
    market_data = relationship("MarketData", back_populates="company", cascade="all, delete-orphan")
    estimates = relationship("FinancialEstimate", back_populates="company", cascade="all, delete-orphan")


class DataSource(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """所有外部数据的来源追溯记录。"""

    __tablename__ = "data_sources"

    provider: Mapped[str] = mapped_column(String(50), nullable=False)
    source_type: Mapped[str] = mapped_column(String(50), nullable=False)  # price/financial/x/profile...
    url: Mapped[Optional[str]] = mapped_column(String(500))
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    period: Mapped[Optional[str]] = mapped_column(String(50))  # FY2025 / 2025Q1 / current
    currency: Mapped[Optional[str]] = mapped_column(String(3))
    unit: Mapped[Optional[str]] = mapped_column(String(20))
    is_actual: Mapped[Optional[bool]] = mapped_column(Boolean)
    is_estimate: Mapped[Optional[bool]] = mapped_column(Boolean)
    raw_meta: Mapped[Optional[dict]] = mapped_column(JSONBType)


class Financial(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "financials"
    __table_args__ = (Index("ix_financials_company_period", "company_id", "period"),)

    company_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    period: Mapped[str] = mapped_column(String(30), nullable=False)
    fiscal_year: Mapped[int] = mapped_column(Integer, nullable=False)
    statement_type: Mapped[str] = mapped_column(String(20), nullable=False)  # income/balance/cashflow
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    unit: Mapped[str] = mapped_column(String(20), default="millions")
    is_actual: Mapped[bool] = mapped_column(Boolean, default=True)
    data: Mapped[dict] = mapped_column(JSONBType, default=dict)
    source_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUIDType, ForeignKey("data_sources.id"))

    company = relationship("Company", back_populates="financials")


class FinancialEstimate(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "financial_estimates"
    __table_args__ = (Index("ix_estimates_company_metric", "company_id", "metric"),)

    company_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    period: Mapped[str] = mapped_column(String(30), nullable=False)
    metric: Mapped[str] = mapped_column(String(50), nullable=False)
    consensus: Mapped[Optional[Decimal]] = mapped_column(Numeric(20, 2))
    high: Mapped[Optional[Decimal]] = mapped_column(Numeric(20, 2))
    low: Mapped[Optional[Decimal]] = mapped_column(Numeric(20, 2))
    n_analysts: Mapped[Optional[int]] = mapped_column(Integer)
    as_of_date: Mapped[Optional[date]] = mapped_column(Date)
    source_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUIDType, ForeignKey("data_sources.id"))

    company = relationship("Company", back_populates="estimates")


class MarketData(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "market_data"

    company_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    price: Mapped[Optional[Decimal]] = mapped_column(Numeric(20, 4))
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    market_cap: Mapped[Optional[Decimal]] = mapped_column(Numeric(20, 2))
    ev: Mapped[Optional[Decimal]] = mapped_column(Numeric(20, 2))
    pe_ratio: Mapped[Optional[Decimal]] = mapped_column(Numeric(20, 2))
    forward_pe: Mapped[Optional[Decimal]] = mapped_column(Numeric(20, 2))
    ev_ebitda: Mapped[Optional[Decimal]] = mapped_column(Numeric(20, 2))
    ps_ratio: Mapped[Optional[Decimal]] = mapped_column(Numeric(20, 2))
    ev_sales: Mapped[Optional[Decimal]] = mapped_column(Numeric(20, 2))
    fcf_yield: Mapped[Optional[Decimal]] = mapped_column(Numeric(20, 4))
    dividend_yield: Mapped[Optional[Decimal]] = mapped_column(Numeric(20, 4))
    beta: Mapped[Optional[Decimal]] = mapped_column(Numeric(20, 4))
    shares_outstanding: Mapped[Optional[Decimal]] = mapped_column(Numeric(20, 2))
    market_time: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    source_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUIDType, ForeignKey("data_sources.id"))

    company = relationship("Company", back_populates="market_data")
