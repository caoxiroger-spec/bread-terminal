"""系统/配置相关 API。"""
from __future__ import annotations

from fastapi import APIRouter
from pathlib import Path

from app.config import settings
from app.services import ai_service
from app.services import alert_service
from app.services import workbook_monitor
from app.services import workbook_news_monitor

router = APIRouter(prefix="/system", tags=["system"])


@router.get("/providers")
def get_providers():
    """返回当前启用的数据源/LLM 配置状态(不暴露任何密钥)。"""
    llm = ai_service.provider_status()
    return {
        "market_data_provider": settings.market_data_provider,
        "yahoo_enabled": settings.yahoo_enabled,
        "x_enabled": settings.x_enabled,
        "x_provider": settings.x_provider,
        "x_configured": bool(settings.x_bearer_token),
        "newsapi_configured": bool(settings.newsapi_key),
        "stock_news_sources": "Google News RSS (中文 / English) + Yahoo Finance RSS",
        "stock_news_requires_key": False,
        "excel_model_enabled": settings.excel_model_enabled,
        "excel_model_root": str(settings.excel_model_dir()),
        "excel_model_root_exists": settings.excel_model_dir().is_dir(),
        "llm_provider": settings.llm_provider,
        "llm_model": llm.get("model") or settings.llm_model,
        "llm_configured": bool(llm.get("configured")),
        "llm_free_models": llm.get("free_models", []),
        "llm_supported_providers": llm.get("supported_providers", []),
        "sec_enabled": settings.sec_enabled,
    }


@router.get("/notifications")
def get_notifications():
    """Aggregate price, news, and alert events for the shared top-bar poll."""
    return {
        "prices": workbook_monitor.recent_events(),
        "news": workbook_news_monitor.recent(),
        "alerts": alert_service.recent_events(),
    }
