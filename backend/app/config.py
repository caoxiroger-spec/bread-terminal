"""应用配置:从 .env 读取,所有敏感信息集中于此。"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# 后端进程的工作目录通常是 backend/(start_backend.cmd 与 launcher 都会切到该目录),
# 而用户编辑的 .env 位于项目根目录。若只写 env_file=".env",根目录的配置不会生效,
# 会出现「改了 .env 但 LLM_PROVIDER 仍是默认值」的问题。这里把根目录 .env 一并纳入加载,
# 同时保留当前工作目录 .env 以便覆盖。
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_ENV_FILES = (str(_PROJECT_ROOT / ".env"), ".env")


_LEGACY_EXCEL_MODEL_ROOT = r"D:\workbudy\2026-08-10-16-39-04"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_ENV_FILES,
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # 应用
    app_name: str = "Bread-terminal"
    app_env: str = "development"
    debug: bool = True
    secret_key: str = "change-me"
    frontend_origin: str = "http://localhost:3000"
    api_prefix: str = "/api"

    # 数据库
    database_url: str = "postgresql+psycopg2://dcf:dcf_password@localhost:5432/dcf_research"

    # Redis / Celery
    redis_url: str = "redis://localhost:6379/0"
    redis_cache_url: str = "redis://localhost:6379/1"
    celery_broker_url: str = "redis://localhost:6379/2"
    celery_result_backend: str = "redis://localhost:6379/3"

    # 缓存 TTL (秒)
    cache_ttl_price: int = 30
    cache_ttl_financials: int = 86400
    # 社交/资讯聚合:源更新较慢且请求耗时,缓存 10 分钟避免每次刷新都重新抓取
    cache_ttl_x: int = 600
    cache_ttl_profile: int = 604800
    cache_ttl_estimates: int = 86400
    # 价格历史(走势图):成功缓存 1 小时,失败缓存 60 秒
    cache_ttl_price_history: int = 3600

    # 数据源
    market_data_provider: str = "tencent"
    price_history_provider: str = "tencent"  # 历史 K 线专用源(eastmoney/yahoo/yfinance/tencent);空则沿用 market_data_provider
    market_data_api_key: str = ""
    yahoo_enabled: bool = True
    alphavantage_api_key: str = ""
    polygon_api_key: str = ""
    fmp_api_key: str = ""
    sec_enabled: bool = True
    sec_user_agent: str = "DCFTerminal research@example.com"

    # User-maintained Excel DCF models (the valuation source of truth)
    excel_model_enabled: bool = True
    # 原始 Excel 模型目录。留空时依次尝试 backend/models 与旧版 Windows 默认目录。
    excel_model_root: str = ""

    # X / social discussion
    x_enabled: bool = False
    x_provider: str = "auto"  # auto | x_api | newsapi | mock
    x_api_key: str = ""
    x_api_key_secret: str = ""
    x_bearer_token: str = ""
    x_access_token: str = ""
    x_access_token_secret: str = ""

    # NewsAPI (https://newsapi.org) 免费替代真实新闻源
    newsapi_key: str = ""

    # LLM
    # 统一配置:LLM_PROVIDER / LLM_BASE_URL / LLM_MODEL / LLM_API_KEY。
    # 仅支持免费模型白名单内的模型(见 app/ai/models.py),默认禁止付费回退。
    llm_provider: str = "mock"  # zhipu(智谱 GLM,OpenAI 兼容) | openai | mock
    llm_model: str = ""
    llm_base_url: str = ""  # 留空则使用 provider 内置的官方地址
    llm_api_key: str = ""  # 只从服务端环境变量/部署平台密钥读取
    llm_max_tokens: int = 2048
    llm_temperature: float = 0.3
    llm_timeout_seconds: float = 60.0
    openai_api_key: str = ""
    openai_base_url: str = ""
    claude_api_key: str = ""
    gemini_api_key: str = ""
    qwen_api_key: str = ""
    qwen_base_url: str = ""
    deepseek_api_key: str = ""
    deepseek_base_url: str = ""

    # 后台任务
    celery_beat_schedule_enabled: bool = True
    # 启动时刷新存储/公司债/公开假设缓存。测试与 CI 应设为 false。
    startup_background_refresh: bool = True

    # Excel
    export_output_dir: str = "./exports"
    export_fcf_mode: str = "millions"  # millions | billions

    # 演示数据
    seed_demo_data: bool = True


    def excel_model_dir(self) -> Path:
        """解析原始模型目录:显式配置 > backend/models > 旧版 Windows 默认目录。

        显式配置即使不存在也原样返回,让 /api/system/providers 能如实报告目录缺失。
        """
        if self.excel_model_root.strip():
            return Path(self.excel_model_root).expanduser()
        bundled = Path(__file__).resolve().parents[1] / "models"
        legacy = Path(_LEGACY_EXCEL_MODEL_ROOT)
        return bundled if bundled.is_dir() or not legacy.is_dir() else legacy


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
