"""数据库初始化辅助(本地开发)。

用法:
    python -m app.database.init

在生产/Docker 中推荐使用 Alembic 迁移(alembic upgrade head)。
此脚本调用 Base.metadata.create_all 创建全部表(适用于首次快速建表)。
"""
from __future__ import annotations

import logging

from app.database.base import Base
from app.database.session import engine
import app.models  # noqa: F401  确保注册

logger = logging.getLogger(__name__)


def create_tables() -> None:
    Base.metadata.create_all(bind=engine)
    logger.info("All tables created (create_all).")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    create_tables()
