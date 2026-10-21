-- ============================================================
-- DCF Research Terminal - Database Initialization Script
-- 用于 Docker (docker-entrypoint-initdb.d) 以及本地手工初始化。
-- 注意:正式 schema 由 Alembic 迁移管理,此脚本仅创建扩展与基础对象。
-- ============================================================

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- 基础枚举类型
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'statement_type') THEN
        CREATE TYPE statement_type AS ENUM ('income', 'balance', 'cashflow');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'unit_type') THEN
        CREATE TYPE unit_type AS ENUM ('raw', 'thousands', 'millions', 'billions');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'scenario_type') THEN
        CREATE TYPE scenario_type AS ENUM ('base', 'bull', 'bear');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'assumption_source') THEN
        CREATE TYPE assumption_source AS ENUM ('auto', 'manual', 'user', 'ai', 'override');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'sentiment_type') THEN
        CREATE TYPE sentiment_type AS ENUM ('positive', 'neutral', 'negative');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'materiality_type') THEN
        CREATE TYPE materiality_type AS ENUM ('high', 'medium', 'low');
    END IF;
END$$;

-- 基础索引辅助(可选)。正式表结构由 Alembic 创建。
