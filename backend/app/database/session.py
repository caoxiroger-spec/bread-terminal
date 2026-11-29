"""数据库会话管理。

支持 PostgreSQL(默认)与 SQLite(本地快速验证/测试降级)。
SQLite 时不启用 pool_pre_ping 且使用 check_same_thread=False。
"""
from __future__ import annotations

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.config import settings


def apply_sqlite_pragmas(target_engine) -> None:
    """Enable WAL, a busy timeout, and foreign keys on a SQLite engine."""
    if target_engine.dialect.name != "sqlite":
        return

    @event.listens_for(target_engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, connection_record):  # noqa: ARG001
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


_engine_kwargs = {
    "future": True,
}
if settings.database_url.startswith("sqlite"):
    _engine_kwargs.update(pool_pre_ping=False, connect_args={"check_same_thread": False})
else:
    _engine_kwargs["pool_pre_ping"] = True

engine = create_engine(settings.database_url, **_engine_kwargs)
apply_sqlite_pragmas(engine)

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
