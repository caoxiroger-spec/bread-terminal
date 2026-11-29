"""Provider 注册表与工厂。

通过配置选择具体实现,核心业务代码只调用 get_* 工厂函数。
"""
from __future__ import annotations

from typing import Dict, Type

from app.config import settings
from app.providers.base import (
    CompanyProfileProvider,
    EstimateProvider,
    FinancialStatementProvider,
    MarketDataProvider,
    ProviderUnavailableError,
    XProvider,
)

# 具体实现(延迟 import 避免循环依赖)
_PROFILE_PROVIDERS: Dict[str, Type[CompanyProfileProvider]] = {}
_FINANCIAL_PROVIDERS: Dict[str, Type[FinancialStatementProvider]] = {}
_MARKET_PROVIDERS: Dict[str, Type[MarketDataProvider]] = {}
_ESTIMATE_PROVIDERS: Dict[str, Type[EstimateProvider]] = {}
_X_PROVIDERS: Dict[str, Type[XProvider]] = {}


def _load_implementations():
    from app.providers.eastmoney import EastMoneyMarketProvider
    from app.providers.mock import (
        MockEstimateProvider,
        MockFinancialProvider,
        MockMarketProvider,
        MockProfileProvider,
    )
    from app.providers.newsapi_x import NewsApiXProvider
    from app.providers.social import SocialAggregateProvider
    from app.providers.tencent import TencentMarketProvider, TencentProfileProvider
    from app.providers.x import MockXProvider, TwitterAPIProvider
    from app.providers.yahoo import (
        YahooEstimateProvider,
        YahooFinancialProvider,
        YahooMarketProvider,
        YahooProfileProvider,
    )

    _PROFILE_PROVIDERS.setdefault("mock", MockProfileProvider)
    _PROFILE_PROVIDERS.setdefault("yahoo", YahooProfileProvider)
    _PROFILE_PROVIDERS.setdefault("tencent", TencentProfileProvider)
    _FINANCIAL_PROVIDERS.setdefault("mock", MockFinancialProvider)
    _FINANCIAL_PROVIDERS.setdefault("yahoo", YahooFinancialProvider)
    _MARKET_PROVIDERS.setdefault("mock", MockMarketProvider)
    _MARKET_PROVIDERS.setdefault("yahoo", YahooMarketProvider)
    _MARKET_PROVIDERS.setdefault("yfinance", YahooMarketProvider)
    _MARKET_PROVIDERS.setdefault("tencent", TencentMarketProvider)
    _MARKET_PROVIDERS.setdefault("eastmoney", EastMoneyMarketProvider)
    _ESTIMATE_PROVIDERS.setdefault("mock", MockEstimateProvider)
    _ESTIMATE_PROVIDERS.setdefault("yahoo", YahooEstimateProvider)
    _X_PROVIDERS.setdefault("mock", MockXProvider)
    _X_PROVIDERS.setdefault("x_api", TwitterAPIProvider)
    _X_PROVIDERS.setdefault("newsapi", NewsApiXProvider)
    _X_PROVIDERS.setdefault("social", SocialAggregateProvider)


_load_implementations()

_instances: Dict[str, object] = {}


def _get(cls: Type, name: str) -> object:
    key = f"{cls.__name__}:{name}"
    if key not in _instances:
        _instances[key] = cls()
    return _instances[key]


def get_company_profile_provider() -> CompanyProfileProvider:
    name = "mock" if not settings.yahoo_enabled else "yahoo"
    return _get(_PROFILE_PROVIDERS[name], name)  # type: ignore[arg-type]


def get_financial_provider() -> FinancialStatementProvider:
    name = "mock" if not settings.yahoo_enabled else "yahoo"
    return _get(_FINANCIAL_PROVIDERS[name], name)  # type: ignore[arg-type]


def get_market_data_provider() -> MarketDataProvider:
    """行情 provider: 优先使用配置的 MARKET_DATA_PROVIDER, 否则按 yahoo/mock 回退。"""
    name = settings.market_data_provider
    if name not in _MARKET_PROVIDERS:
        name = "yahoo" if settings.yahoo_enabled else "mock"
    return _get(_MARKET_PROVIDERS[name], name)  # type: ignore[arg-type]


def get_stock_price_provider() -> MarketDataProvider:
    return get_market_data_provider()


def get_price_history_provider() -> MarketDataProvider:
    """历史 K 线 provider: 优先 price_history_provider,回退 market_data_provider。

    这样可让实时行情继续用稳定的腾讯实时源,而历史走势单独切到 yahoo/yfinance
    (在能访问 Yahoo 的网络下获取真实历史)。
    """
    name = settings.price_history_provider or settings.market_data_provider
    if name not in _MARKET_PROVIDERS:
        name = "yahoo" if settings.yahoo_enabled else "mock"
    return _get(_MARKET_PROVIDERS[name], name)  # type: ignore[arg-type]


def get_estimate_provider() -> EstimateProvider:
    name = "mock" if not settings.yahoo_enabled else "yahoo"
    return _get(_ESTIMATE_PROVIDERS[name], name)  # type: ignore[arg-type]


def get_x_provider() -> XProvider:
    """返回 X/Social discussion provider。

    优先级:
      1. x_provider=x_api 且配置了 x_bearer_token → TwitterAPIProvider(真实 X)。
      2. x_provider=newsapi 且配置了 newsapi_key → NewsApiXProvider(真实新闻)。
      3. x_provider=social → SocialAggregateProvider(StockTwits+Reddit 真实讨论)。
      4. x_provider=auto → 有 X Token 用 X, 有 NewsAPI Key 用 NewsAPI,
         否则 SocialAggregateProvider(真实聚合,替代旧的演示 mock)。
      5. 显式 mock 或未知值 → MockXProvider(演示数据,is_demo=True)。
    """
    provider_name = (settings.x_provider or "auto").lower()

    if provider_name in ("x_api", "twitter"):
        if settings.x_bearer_token:
            return _X_PROVIDERS["x_api"](settings.x_bearer_token)  # type: ignore[arg-type]
        raise ProviderUnavailableError("x_provider=x_api 但 X_BEARER_TOKEN 未配置")

    if provider_name == "newsapi":
        if settings.newsapi_key:
            return _X_PROVIDERS["newsapi"](settings.newsapi_key)  # type: ignore[arg-type]
        raise ProviderUnavailableError("x_provider=newsapi 但 NEWSAPI_KEY 未配置")

    if provider_name == "social":
        return _get(_X_PROVIDERS["social"], "social")  # type: ignore[arg-type]

    if provider_name == "auto":
        if settings.x_bearer_token:
            return _X_PROVIDERS["x_api"](settings.x_bearer_token)  # type: ignore[arg-type]
        if settings.newsapi_key:
            return _X_PROVIDERS["newsapi"](settings.newsapi_key)  # type: ignore[arg-type]
        # 默认使用真实社交聚合(替代演示 mock)
        return _get(_X_PROVIDERS["social"], "social")  # type: ignore[arg-type]

    # 显式 mock 或未知值
    return _get(_X_PROVIDERS["mock"], "mock")  # type: ignore[arg-type]
