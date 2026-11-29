"""演示数据种子任务。

仅当 SEED_DEMO_DATA=true 时写入演示公司(NVDA 等)到数据库,
供无 API Key 的本地环境演示。所有演示数据在 DB 中通过 DataSource 标记 is_mock。
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from app.config import settings
from app.database.session import SessionLocal
from app.models.company import Company, DataSource
from app.tasks.celery_app import celery_app

logger = logging.getLogger(__name__)

_DEMO_TICKERS = ["NVDA", "AMD", "AVGO", "MU", "TSM"]


@celery_app.task(name="app.tasks.seed.seed_demo")
def seed_demo() -> dict:
    if not settings.seed_demo_data:
        return {"status": "skipped", "reason": "SEED_DEMO_DATA=false"}

    db = SessionLocal()
    seeded = 0
    try:
        from app.providers.mock import MockProfileProvider
        provider = MockProfileProvider()
        for ticker in _DEMO_TICKERS:
            exists = db.query(Company).filter(Company.ticker == ticker).first()
            if exists:
                continue
            prof = provider.get_profile(ticker)
            src = DataSource(
                provider="mock",
                source_type="profile",
                currency=prof.get("currency", "USD"),
                retrieved_at=datetime.now(timezone.utc),
                is_actual=True,
                raw_meta={"is_mock": True, "warning": "演示数据"},
            )
            db.add(src)
            db.flush()
            company = Company(
                ticker=ticker,
                name=prof["name"],
                exchange=prof.get("exchange"),
                currency=prof.get("currency", "USD"),
                sector=prof.get("sector"),
                industry=prof.get("industry"),
                country=prof.get("country"),
                website=prof.get("website"),
                description=prof.get("description"),
                last_updated=datetime.now(timezone.utc),
            )
            db.add(company)
            seeded += 1
        db.commit()
        return {"status": "ok", "seeded": seeded, "total_demo": len(_DEMO_TICKERS)}
    except Exception as e:  # pragma: no cover
        db.rollback()
        logger.exception("seed_demo failed")
        return {"status": "error", "error": str(e)}
    finally:
        db.close()


def run_seed_if_needed() -> None:
    """供本地启动时直接调用(避免依赖 Celery)。"""
    try:
        seed_demo()
    except Exception:
        # 数据库可能尚未就绪,静默
        logger.warning("seed skipped (db not ready?)")


if __name__ == "__main__":
    run_seed_if_needed()
