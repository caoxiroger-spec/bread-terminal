"""数据源 Provider 层(可替换适配器)。"""
from app.providers.base import (
    CompanyProfileProvider,
    EstimateProvider,
    FinancialStatementProvider,
    MarketDataProvider,
    NewsProvider,
    ProviderError,
    ProviderUnavailableError,
    StockPriceProvider,
    XProvider,
)
from app.providers.registry import (
    get_company_profile_provider,
    get_estimate_provider,
    get_financial_provider,
    get_market_data_provider,
    get_stock_price_provider,
)

__all__ = [
    "CompanyProfileProvider",
    "FinancialStatementProvider",
    "MarketDataProvider",
    "EstimateProvider",
    "NewsProvider",
    "StockPriceProvider",
    "XProvider",
    "ProviderError",
    "ProviderUnavailableError",
    "get_company_profile_provider",
    "get_financial_provider",
    "get_market_data_provider",
    "get_estimate_provider",
    "get_stock_price_provider",
]
