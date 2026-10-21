"""Excel 导出 API(P4:异步任务 + 轮询 + 下载)。"""
from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.config import settings
from app.services import excel_service

router = APIRouter(prefix="/export", tags=["export"])


class ExportRequest(BaseModel):
    ticker: str = Field(..., description="股票代码")
    scenario: str = "base"
    unit: str = "millions"  # millions | billions
    assumptions: Optional[Dict[str, Any]] = None
    x_posts: Optional[List[Dict[str, Any]]] = None
    x_summary: Optional[Dict[str, Any]] = None


@router.post("/excel")
def export_excel(req: ExportRequest):
    """创建 Excel 导出任务,返回 file_id 供前端轮询。"""
    try:
        file_id = excel_service.create_export_job(
            ticker=req.ticker,
            scenario=req.scenario,
            unit=req.unit,
            assumptions=req.assumptions,
            x_posts=req.x_posts,
            x_summary=req.x_summary,
        )
        return {
            "file_id": file_id,
            "status": "pending",
            "poll_url": f"/api/export/{file_id}",
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{file_id}")
def get_export(file_id: str):
    """轮询查询导出任务状态与结果。"""
    return excel_service.get_export_status(file_id)


@router.get("/{file_id}/download")
def download_export(file_id: str):
    """下载已生成的 Excel 文件。"""
    status = excel_service.get_export_status(file_id)
    if status["status"] != "completed" or not status.get("file_path"):
        raise HTTPException(status_code=404, detail="导出尚未完成或不存在")
    fp = status["file_path"]
    if not os.path.exists(fp):
        raise HTTPException(status_code=404, detail="导出文件已被清理")
    return FileResponse(
        fp,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=status.get("filename", os.path.basename(fp)),
    )
