"""X (Twitter) 讨论跟踪 API。

P3 完整实现。无论是否配置官方 X API,均返回结构化结果:
  - 配置官方 X API(Bearer Token)时返回真实帖子。
  - 否则返回演示帖子(is_demo=True,明确标注)。
数据诚实原则:mock 数据绝不伪装真实。
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services import x_service

router = APIRouter(prefix="/company/{ticker}/x", tags=["x"])


class ImpactApplyRequest(BaseModel):
    impact: dict = Field(..., description="用户确认的 DCF 影响建议")


@router.get("/posts")
def get_x_posts(ticker: str, limit: int = 50):
    return x_service.get_posts(ticker, limit)


@router.get("")
def get_x_posts_root(ticker: str, limit: int = 50):
    return x_service.get_posts(ticker, limit)


@router.get("/summary")
def get_x_summary(ticker: str):
    return x_service.get_summary(ticker)


@router.get("/events")
def get_x_events(ticker: str):
    return x_service.get_events(ticker)


@router.get("/dcf-impacts")
def get_x_dcf_impacts(ticker: str):
    return x_service.get_dcf_impacts(ticker)


@router.post("/apply-impact")
def apply_x_impact(ticker: str, req: ImpactApplyRequest):
    if not req.impact:
        raise HTTPException(status_code=400, detail="impact 不能为空")
    return x_service.apply_impact(ticker, req.impact)
