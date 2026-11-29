"""Excel 导出服务(P4:异步生成 + 轮询契约)。

由于本项目 P4 阶段不引入 Celery/Redis 依赖,采用内存 job registry +
后台 `threading.Thread` 生成,以满足前端 `POST /api/export/excel` →
`GET /api/export/{file_id}` 的异步轮询契约。
"""
from __future__ import annotations

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Optional

from app.config import settings
from app.excel.generator import generate

# 内存任务注册表:file_id -> job
_JOBS: Dict[str, Dict[str, Any]] = {}
_LOCK = threading.Lock()
_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="excel-export")
_JOB_LIMIT = 100
_JOB_TTL = timedelta(hours=24)


def _new_job() -> Dict[str, Any]:
    return {
        "file_id": uuid.uuid4().hex,
        "status": "pending",
        "progress": 0,
        "message": "排队中",
        "created_at": datetime.now().isoformat(),
        "started_at": None,
        "finished_at": None,
        "result": None,
        "error": None,
    }



def _created_at(job: Dict[str, Any]) -> datetime | None:
    raw = job.get("created_at")
    if isinstance(raw, datetime):
        return raw
    try:
        return datetime.fromisoformat(str(raw))
    except (TypeError, ValueError):
        return None


def _unlink_export(job: Dict[str, Any]) -> None:
    raw = (job.get("result") or {}).get("file_path")
    if not raw:
        return
    path = Path(raw)
    try:
        path = path.resolve()
        root_dir = settings.export_dir().resolve()
        if path.is_relative_to(root_dir) and path.is_file():
            path.unlink()
    except OSError:
        return


def _purge_jobs() -> None:
    """Drop jobs older than 24h or beyond the 100-job cap, and remove files."""
    now = datetime.now()
    expired: list[str] = []
    for file_id, job in _JOBS.items():
        created = _created_at(job)
        if created is not None and now - created > _JOB_TTL:
            expired.append(file_id)
    for file_id in expired:
        job = _JOBS.pop(file_id, None)
        if job:
            _unlink_export(job)
    overflow = len(_JOBS) - _JOB_LIMIT
    if overflow <= 0:
        return
    def sort_key(item: tuple[str, Dict[str, Any]]):
        _file_id, job = item
        created = _created_at(job) or now
        running = job.get("status") in {"pending", "running"}
        return (running, created)
    for file_id, job in sorted(_JOBS.items(), key=sort_key):
        if overflow <= 0:
            break
        if job.get("status") in {"pending", "running"}:
            continue
        _JOBS.pop(file_id, None)
        _unlink_export(job)
        overflow -= 1


def _run(file_id: str, payload: Dict[str, Any]):
    """Background export body. All job writes happen under the lock."""
    try:
        with _LOCK:
            job = _JOBS.get(file_id)
            if job is None:
                return
            job["status"] = "running"
            job["progress"] = 30
            job["started_at"] = datetime.now().isoformat()
            job["message"] = "正在生成 Excel 工作簿…"
        result = generate(
            ticker=payload["ticker"],
            scenario=payload.get("scenario", "base"),
            unit=payload.get("unit", "millions"),
            assumptions=payload.get("assumptions"),
            x_posts=payload.get("x_posts"),
            x_summary=payload.get("x_summary"),
        )
        with _LOCK:
            job = _JOBS.get(file_id)
            if job is None:
                return
            job["progress"] = 90
            job["message"] = "正在运行公式审计…"
            job["result"] = {
                "file_id": job["file_id"],
                "file_path": result["file_path"],
                "filename": result["filename"],
                "sheets": result["sheets"],
                "audit": result["audit"],
                "is_demo": result["is_demo"],
            }
            job["status"] = "completed"
            job["progress"] = 100
            job["finished_at"] = datetime.now().isoformat()
            job["message"] = "导出完成"
    except Exception as e:  # noqa: BLE001
        with _LOCK:
            job = _JOBS.get(file_id)
            if job is None:
                return
            job["status"] = "failed"
            job["progress"] = 100
            job["finished_at"] = datetime.now().isoformat()
            job["message"] = f"生成失败: {e}"
            job["error"] = str(e)


def create_export_job(
    ticker: str,
    scenario: str = "base",
    unit: str = "millions",
    assumptions: Optional[Dict[str, Any]] = None,
    x_posts: Optional[list] = None,
    x_summary: Optional[Dict[str, Any]] = None,
) -> str:
    """创建导出任务并立即在后台线程执行,返回 file_id。"""
    job = _new_job()
    job["ticker"] = ticker
    payload = {
        "ticker": ticker,
        "scenario": scenario,
        "unit": unit,
        "assumptions": assumptions,
        "x_posts": x_posts,
        "x_summary": x_summary,
    }
    with _LOCK:
        _JOBS[job["file_id"]] = job
        _purge_jobs()
    _EXECUTOR.submit(_run, job["file_id"], payload)
    return job["file_id"]


def get_export_status(file_id: str) -> Dict[str, Any]:
    """轮询查询任务状态。"""
    with _LOCK:
        job = _JOBS.get(file_id)
        if job is None:
            return {
                "file_id": file_id,
                "status": "not_found",
                "message": "导出任务不存在",
                "data_available": False,
            }
        result = {
            "file_id": job["file_id"],
            "ticker": job.get("ticker"),
            "status": job["status"],
            "progress": job["progress"],
            "message": job["message"],
            "created_at": job["created_at"],
            "started_at": job["started_at"],
            "finished_at": job["finished_at"],
            "data_available": job["status"] == "completed",
        }
        payload = dict(job["result"]) if job.get("result") else None
        error = job.get("error")
    if payload:
        result["filename"] = payload["filename"]
        result["sheets"] = payload["sheets"]
        result["audit"] = payload["audit"]
        result["is_demo"] = payload["is_demo"]
    if error:
        result["error"] = error
    return result


def get_export_file_path(file_id: str) -> Optional[Path]:
    """Return the generated file only if it stays inside the export directory."""
    with _LOCK:
        job = _JOBS.get(file_id)
        if job is None or job.get("status") != "completed":
            return None
        payload = job.get("result") or {}
        raw = payload.get("file_path")
    if not raw:
        return None
    path = Path(raw).resolve()
    root_dir = settings.export_dir().resolve()
    if not path.is_relative_to(root_dir):
        return None
    return path if path.is_file() else None
