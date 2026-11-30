"""FastAPI 应用入口。"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import (
    ai,
    alerts,
    company,
    dcf,
    export,
    guidance,
    management,
    market,
    news,
    stock_news,
    system,
    user,
    watchlist,
    workbooks,
    x,
)
from app.api import corporate_bonds as corporate_bonds_api
from app.api import storage_sector as storage_sector_api
from app.config import settings
from app.security import (
    TRUSTED_ORIGIN_REGEX,
    check_rate_limit,
    check_write_token,
    is_trusted_origin,
)
from app.services import storage_sector, workbook_monitor


@asynccontextmanager
async def lifespan(_: FastAPI):
    """建表(幂等)后启动模型监控、新闻监控与价格预警的后台线程;服务停止时一并停止。"""
    from app.database.init import create_tables
    from app.services import corporate_bonds, public_assumption_sources

    create_tables()
    workbook_monitor.start()
    should_refresh = (
        settings.startup_background_refresh
        and not os.environ.get("PYTEST_CURRENT_TEST")
    )
    if should_refresh:
        storage_sector.request_refresh("backend-startup")
        public_assumption_sources.request_refresh()
        corporate_bonds.request_refresh("backend-startup")
    try:
        yield
    finally:
        workbook_monitor.stop()
        storage_sector.stop()
        public_assumption_sources.stop()
        corporate_bonds.stop()


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="DCF Investment Research Terminal - 专业投研估值工作台",
    lifespan=lifespan,
)

# Local and LAN browsers may call the API; public third-party Origins cannot.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_origin_regex=TRUSTED_ORIGIN_REGEX,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def reject_public_write_origins(request: Request, call_next):
    """Block mutating requests from a public Origin; allow LAN and no Origin."""
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        origin = request.headers.get("origin")
        if origin and not is_trusted_origin(origin):
            return JSONResponse(
                {"detail": "仅允许本机或局域网工作台访问"},
                status_code=403,
            )
        token_error = check_write_token(request)
        if token_error is not None:
            return token_error
        limit_error = check_rate_limit(request)
        if limit_error is not None:
            return limit_error
    return await call_next(request)


@app.get("/")
def root():
    return {"service": settings.app_name, "status": "ok"}


@app.get("/health")
def health():
    return {"status": "ok", "service": "Bread-terminal", "version": "1.0.0"}


app.include_router(company.router, prefix=settings.api_prefix)
app.include_router(stock_news.router, prefix=settings.api_prefix)
app.include_router(workbooks.router, prefix=settings.api_prefix)
app.include_router(dcf.router, prefix=settings.api_prefix)
app.include_router(x.router, prefix=settings.api_prefix)
app.include_router(guidance.router, prefix=settings.api_prefix)
app.include_router(management.router, prefix=settings.api_prefix)
app.include_router(ai.router, prefix=settings.api_prefix)
app.include_router(export.router, prefix=settings.api_prefix)
app.include_router(market.router, prefix=settings.api_prefix)
app.include_router(news.router, prefix=settings.api_prefix)
app.include_router(user.router, prefix=settings.api_prefix)
app.include_router(watchlist.router, prefix=settings.api_prefix)
app.include_router(alerts.router, prefix=settings.api_prefix)
app.include_router(system.router, prefix=settings.api_prefix)

app.include_router(storage_sector_api.router, prefix=settings.api_prefix)
app.include_router(corporate_bonds_api.router, prefix=settings.api_prefix)
