"""Optional inner write token and rate limits for mutating API routes.

Origin checks stay in local_origins / the write-origin middleware. This module
adds two extra layers that can be enabled without breaking local or LAN use:

- An inner write token is enforced only when WRITE_GUARD_TOKEN is set. Leave it
  empty for ordinary local browser use. When a later Cloudflare Access entry is
  configured, set the same token on the Next.js proxy and FastAPI.
- Per-client rate limits apply to /api/ai/* and refresh endpoints. Limits are
  skipped during pytest unless BREAD_TEST_RATE_LIMITS=1.
"""
from __future__ import annotations

import os
import threading
import time
from collections import defaultdict, deque

from fastapi import Request
from fastapi.responses import JSONResponse

from app.config import settings

WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
DEFAULT_WRITE_GUARD_HEADER = "X-Bread-Write-Token"

_windows: dict[tuple[str, str], deque[float]] = defaultdict(deque)
_lock = threading.Lock()


def _testing() -> bool:
    return bool(os.environ.get("PYTEST_CURRENT_TEST")) and not os.environ.get(
        "BREAD_TEST_RATE_LIMITS"
    )


def client_ip(request: Request) -> str:
    host = request.client.host if request.client else ""
    return host or "unknown"


def is_ai_path(path: str) -> bool:
    return path == "/api/ai" or path.startswith("/api/ai/")


def is_refresh_path(path: str) -> bool:
    normalized = path.rstrip("/")
    return normalized.endswith("/refresh")


def check_write_token(request: Request) -> JSONResponse | None:
    if request.method not in WRITE_METHODS:
        return None
    token = (settings.write_guard_token or "").strip()
    if not token:
        return None
    header = (settings.write_guard_header or DEFAULT_WRITE_GUARD_HEADER).strip()
    got = request.headers.get(header)
    if got != token:
        return JSONResponse({"detail": "写操作缺少有效的内部校验"}, status_code=403)
    return None


def check_rate_limit(request: Request) -> JSONResponse | None:
    if request.method not in WRITE_METHODS or _testing():
        return None
    path = request.url.path
    if is_ai_path(path):
        bucket = "ai"
        limit = max(1, int(settings.write_rate_limit_ai_per_minute))
    elif is_refresh_path(path):
        bucket = "refresh"
        limit = max(1, int(settings.write_rate_limit_refresh_per_minute))
    else:
        return None
    now = time.monotonic()
    key = (bucket, client_ip(request))
    with _lock:
        window = _windows[key]
        cutoff = now - 60
        while window and window[0] <= cutoff:
            window.popleft()
        if len(window) >= limit:
            return JSONResponse({"detail": "请求过于频繁，请稍后再试"}, status_code=429)
        window.append(now)
    return None


def reset_rate_limits() -> None:
    with _lock:
        _windows.clear()
