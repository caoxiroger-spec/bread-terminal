"""AI 投资研究 API。"""
from __future__ import annotations

import json
from typing import Iterator

from fastapi import APIRouter
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel

from app.services import ai_service

router = APIRouter(prefix="/ai", tags=["ai"])

_INTERNAL_ERROR = {
    "ok": False,
    "ai_configured": False,
    "answer": None,
    "error": {"code": "internal_error", "message": "AI 研究请求处理失败,请稍后重试。"},
}


class ResearchRequest(BaseModel):
    ticker: str
    question: str = "What is the current investment thesis?"


@router.get("/status")
def status():
    """返回当前 LLM Provider 的模型名与连接状态(不含任何密钥)。"""
    return ai_service.provider_status()


@router.post("/research")
def research(req: ResearchRequest):
    try:
        return ai_service.research(req.ticker, req.question)
    except Exception:  # noqa: BLE001 - 不向前端泄露堆栈或密钥
        return JSONResponse(status_code=500, content={**_INTERNAL_ERROR, "ticker": req.ticker})


@router.post("/research/stream")
def research_stream(req: ResearchRequest):
    """SSE 流式研究:status / delta / result / error 事件。"""

    def event_stream() -> Iterator[str]:
        def send(payload: dict) -> str:
            return f"data: {json.dumps(payload, ensure_ascii=False, default=str)}\n\n"

        try:
            for event in ai_service.research_stream(req.ticker, req.question):
                yield send(event)
        except Exception:  # noqa: BLE001
            yield send({"type": "error", "data": {**_INTERNAL_ERROR, "ticker": req.ticker}})

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )
