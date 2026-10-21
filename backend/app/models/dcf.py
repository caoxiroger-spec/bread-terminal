"""DCF 模型相关实体。"""
from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.database.types import JSONBType, UUIDType


class DCFModel(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "dcf_models"

    company_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), default="Base Model")
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_by: Mapped[Optional[str]] = mapped_column(String(50))  # user_id / "system"
    is_locked: Mapped[bool] = mapped_column(Boolean, default=False)

    assumptions = relationship("DCFAssumption", back_populates="model", cascade="all, delete-orphan")
    scenarios = relationship("DCFScenario", back_populates="model", cascade="all, delete-orphan")
    results = relationship("DCFResult", back_populates="model", cascade="all, delete-orphan")


class DCFAssumption(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "dcf_assumptions"

    dcf_model_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType, ForeignKey("dcf_models.id", ondelete="CASCADE"), nullable=False, index=True
    )
    key: Mapped[str] = mapped_column(String(80), nullable=False)  # e.g. wacc, terminal_growth, rev_growth_2027
    value: Mapped[Optional[Decimal]] = mapped_column(Numeric(20, 6))
    source: Mapped[str] = mapped_column(String(20), default="user")  # auto/manual/user/ai/override
    is_override: Mapped[bool] = mapped_column(Boolean, default=False)
    applied: Mapped[bool] = mapped_column(Boolean, default=True)
    applied_at: Mapped[Optional[DateTime]] = mapped_column(DateTime(timezone=True))
    note: Mapped[Optional[str]] = mapped_column(String(500))

    model = relationship("DCFModel", back_populates="assumptions")


class DCFScenario(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "dcf_scenarios"

    dcf_model_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType, ForeignKey("dcf_models.id", ondelete="CASCADE"), nullable=False, index=True
    )
    scenario_type: Mapped[str] = mapped_column(String(10), nullable=False)  # base/bull/bear
    params: Mapped[dict] = mapped_column(JSONBType, default=dict)
    probability: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 4))  # 0-1

    model = relationship("DCFModel", back_populates="scenarios")


class DCFResult(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "dcf_results"

    dcf_model_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType, ForeignKey("dcf_models.id", ondelete="CASCADE"), nullable=False, index=True
    )
    scenario: Mapped[str] = mapped_column(String(10), default="base")
    fcff_series: Mapped[Optional[dict]] = mapped_column(JSONBType)
    ev: Mapped[Optional[Decimal]] = mapped_column(Numeric(20, 2))
    equity_value: Mapped[Optional[Decimal]] = mapped_column(Numeric(20, 2))
    intrinsic_per_share: Mapped[Optional[Decimal]] = mapped_column(Numeric(20, 4))
    upside: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 4))  # %
    terminal_value: Mapped[Optional[Decimal]] = mapped_column(Numeric(20, 2))
    bridge: Mapped[Optional[dict]] = mapped_column(JSONBType)  # DCF 桥接图数据

    model = relationship("DCFModel", back_populates="results")


class SensitivityAnalysis(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "sensitivity_analysis"

    dcf_model_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType, ForeignKey("dcf_models.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dim_x: Mapped[str] = mapped_column(String(20), nullable=False)  # wacc / terminal_growth
    x_range: Mapped[Optional[dict]] = mapped_column(JSONBType)
    y_range: Mapped[Optional[dict]] = mapped_column(JSONBType)
    grid: Mapped[Optional[dict]] = mapped_column(JSONBType)  # 二维结果
