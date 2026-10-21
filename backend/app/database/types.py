"""数据库类型兼容层。

PostgreSQL 使用 JSONB/UUID;SQLite 降级为 JSON/UUID 文本,
以便本地开发与测试无需安装 PostgreSQL。
"""
from __future__ import annotations

import uuid

from sqlalchemy import JSON, String
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.types import TypeDecorator

from app.config import settings

_is_sqlite = settings.database_url.startswith("sqlite")


class SqliteUUID(TypeDecorator):
    """SQLite 下将 UUID 存为 36 字符字符串。"""
    impl = String(36)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, uuid.UUID):
            return str(value)
        return str(value)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        try:
            return uuid.UUID(value)
        except (TypeError, ValueError):
            return value


if _is_sqlite:
    JSONBType = JSON
    UUIDType = SqliteUUID
else:
    JSONBType = JSONB
    UUIDType = PGUUID
