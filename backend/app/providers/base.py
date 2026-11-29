"""数据源抽象接口(Provider Interface)。

所有 Provider 实现这些抽象基类。核心业务代码只依赖这些接口,
从而可以无缝替换具体数据源(Yahoo / AlphaVantage / Polygon / FMP / SEC / X)。

重要:任何 Provider 返回的数据都必须携带来源元数据(source meta),
供上层写入 data_sources 表,实现「数据诚实」。
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


class ProviderError(Exception):
    """Provider 通用错误。"""

    def __init__(self, message: str, code: str = "PROVIDER_ERROR", retry_after: Optional[int] = None):
        super().__init__(message)
        self.message = message
        self.code = code
        self.retry_after = retry_after


class ProviderUnavailableError(ProviderError):
    """数据源不可用(未配置 / 网络失败 / 认证失败)。"""

    def __init__(self, message: str = "Data Provider unavailable", retry_after: Optional[int] = None):
        super().__init__(message, code="PROVIDER_UNAVAILABLE", retry_after=retry_after)


class ProviderTimeoutError(ProviderError):
    def __init__(self, message: str = "Provider request timed out"):
        super().__init__(message, code="PROVIDER_TIMEOUT")


class ProviderRateLimitError(ProviderError):
    def __init__(self, message: str = "Provider rate limit exceeded", retry_after: Optional[int] = None):
        super().__init__(message, code="PROVIDER_RATE_LIMIT", retry_after=retry_after)


class ProviderAuthError(ProviderError):
    def __init__(self, message: str = "Provider authentication failed"):
        super().__init__(message, code="PROVIDER_AUTH_ERROR")


class ProviderMissingDataError(ProviderError):
    def __init__(self, message: str = "Required data is unavailable"):
        super().__init__(message, code="PROVIDER_MISSING_DATA")


@dataclass
class SourceMeta:
    """数据来源元数据(必须记录,用于数据诚实)。"""

    provider: str
    source_type: str  # price / financial / profile / estimate / x ...
    url: Optional[str] = None
    retrieved_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    period: Optional[str] = None
    currency: Optional[str] = None
    unit: Optional[str] = None
    is_actual: Optional[bool] = True
    is_estimate: Optional[bool] = False
    raw_meta: Dict[str, Any] = field(default_factory=dict)


class CompanyProfileProvider(ABC):
    name = "base_profile"

    @abstractmethod
    def get_profile(self, ticker: str) -> Dict[str, Any]:
        """返回公司基本信息 dict。"""

    @abstractmethod
    def search(self, query: str) -> List[Dict[str, Any]]:
        """搜索公司,返回候选列表。"""

    @abstractmethod
    def normalize_ticker(self, ticker: str) -> str:
        """标准化 ticker。"""


class FinancialStatementProvider(ABC):
    name = "base_financial"

    @abstractmethod
    def get_financials(self, ticker: str, years: int = 10) -> Dict[str, Any]:
        """返回 income / balance / cashflow 历史数据。"""


class MarketDataProvider(ABC):
    name = "base_market"

    @abstractmethod
    def get_price(self, ticker: str) -> Dict[str, Any]:
        """返回实时价格。"""

    @abstractmethod
    def get_market_snapshot(self, ticker: str) -> Dict[str, Any]:
        """返回市值/EV/PE/EV-EBITDA 等市场快照。"""


class StockPriceProvider(MarketDataProvider):
    """实时价格专用接口(与 MarketDataProvider 同构,保留独立抽象以便扩展)。"""


class EstimateProvider(ABC):
    name = "base_estimate"

    @abstractmethod
    def get_estimates(self, ticker: str) -> Dict[str, Any]:
        """返回分析师预期(营收/EBIT/EPS 共识、high/low/analyst count)。"""


class NewsProvider(ABC):
    name = "base_news"

    @abstractmethod
    def get_news(self, ticker: str, limit: int = 20) -> List[Dict[str, Any]]:
        """返回新闻条目。"""


class XProvider(ABC):
    """X (Twitter) 官方 API 接口。"""

    name = "base_x"
    configured: bool = False

    @abstractmethod
    def get_recent_posts(
        self,
        query: str,
        max_results: int = 50,
        since_minutes: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """通过官方 API 拉取最近帖子。"""

    def is_configured(self) -> bool:
        return self.configured
