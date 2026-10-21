"""公司 / 财务 / 市场数据的 Pydantic schema。"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class CompanyOut(BaseModel):
    ticker: str
    name: str
    exchange: Optional[str] = None
    currency: Optional[str] = None
    sector: Optional[str] = None
    industry: Optional[str] = None
    country: Optional[str] = None
    description: Optional[str] = None
    website: Optional[str] = None
    last_updated: Optional[datetime] = None


class MarketDataOut(BaseModel):
    price: Optional[Decimal] = None
    change_percent: Optional[Decimal] = None  # 当日涨跌幅 (%)
    currency: Optional[str] = None
    market_cap: Optional[Decimal] = None
    ev: Optional[Decimal] = None
    pe_ratio: Optional[Decimal] = None
    forward_pe: Optional[Decimal] = None
    ev_ebitda: Optional[Decimal] = None
    ps_ratio: Optional[Decimal] = None
    ev_sales: Optional[Decimal] = None
    fcf_yield: Optional[Decimal] = None
    dividend_yield: Optional[Decimal] = None
    beta: Optional[Decimal] = None
    shares_outstanding: Optional[Decimal] = None
    fifty_two_week_high: Optional[Decimal] = None
    fifty_two_week_low: Optional[Decimal] = None
    market_time: Optional[datetime] = None
    source: Optional[Dict[str, Any]] = None
    data_age_seconds: Optional[int] = None
    last_updated: Optional[datetime] = None
    data_available: bool = True
    is_demo: bool = False
    warning: Optional[str] = None


class FinancialDataOut(BaseModel):
    period: str
    fiscal_year: int
    statement_type: str
    currency: Optional[str] = None
    unit: Optional[str] = None
    is_actual: bool = True
    data: Dict[str, Any] = Field(default_factory=dict)
    source: Optional[Dict[str, Any]] = None


class SearchResult(BaseModel):
    ticker: str
    name: str
    exchange: Optional[str] = None
    currency: Optional[str] = None
    sector: Optional[str] = None


class CompanySnapshot(BaseModel):
    """Dashboard 顶部快照。"""
    company: CompanyOut
    market: Optional[MarketDataOut] = None
