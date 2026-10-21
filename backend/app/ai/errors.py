"""LLM 调用错误类型。

用统一的错误码区分「配置缺失 / Provider 不支持 / 鉴权失败 / 限流 / 额度耗尽 /
超时 / 上游异常」,便于 API 与前端展示明确原因。

安全约束:message 中绝不包含 API Key 或请求头内容。
"""
from __future__ import annotations

from typing import Dict, Optional


class LLMError(RuntimeError):
    """LLM 调用错误基类。"""

    code: str = "llm_error"
    http_status: int = 502

    def __init__(self, message: str, *, detail: Optional[str] = None) -> None:
        super().__init__(message)
        self.message = message
        self.detail = detail or ""

    def to_dict(self) -> Dict[str, str]:
        return {"code": self.code, "message": self.message}


class LLMConfigError(LLMError):
    """配置缺失(未设置 LLM_PROVIDER / LLM_API_KEY 等)。"""

    code = "missing_config"
    http_status = 503


class LLMUnsupportedProviderError(LLMError):
    """LLM_PROVIDER 指向了未实现的平台。"""

    code = "unsupported_provider"
    http_status = 400


class LLMModelNotAllowedError(LLMError):
    """模型不在免费白名单内,或命中收费模型拦截。"""

    code = "model_not_allowed"
    http_status = 400


class LLMAuthError(LLMError):
    """鉴权失败(Key 无效/过期/无权限)。"""

    code = "auth_failed"
    http_status = 401


class LLMRateLimitError(LLMError):
    """触发限流(429)。"""

    code = "rate_limited"
    http_status = 429


class LLMQuotaError(LLMError):
    """额度/余额耗尽。"""

    code = "quota_exhausted"
    http_status = 429


class LLMTimeoutError(LLMError):
    """请求超时。"""

    code = "timeout"
    http_status = 504


class LLMEmptyResponseError(LLMError):
    """模型返回空内容。"""

    code = "empty_response"
    http_status = 502


class LLMUpstreamError(LLMError):
    """上游返回异常状态或无法连接。"""

    code = "upstream_error"
    http_status = 502
