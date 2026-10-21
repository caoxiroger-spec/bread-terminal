"""数据库会话管理。

支持 PostgreSQL(默认)与 SQLite(本地快速验证/测试降级)。
SQLite 时不启用 pool_pre_ping 且使用 check_same_thread=False。
"""
from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import settings

_engine_kwargs = {
    "future": True,
}
if settings.database_url.startswith("sqlite"):
    _engine_kwargs.update(pool_pre_ping=False, connect_args={"check_same_thread": False})
else:
    _engine_kwargs["pool_pre_ping"] = True

engine = create_engine(settings.database_url, **_engine_kwargs)

SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    future=True,
)


def get_db():
    """FastAPI 依赖:提供数据库会话。"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
