"""AI / LLM 接入测试。

覆盖:配置缺失、Provider 不支持、模型白名单、鉴权失败、429 限流、
额度耗尽、超时、空数据、正常响应、流式输出、以及 .env 加载路径。

说明:这些用例使用注入的假 HTTP 客户端,属于「模拟测试」,
不代表已经完成真实 API 调用。
"""
from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.ai.errors import (
    LLMAuthError,
    LLMConfigError,
    LLMEmptyResponseError,
    LLMModelNotAllowedError,
    LLMQuotaError,
    LLMRateLimitError,
    LLMTimeoutError,
)
from app.ai.providers.openai_compatible import OpenAICompatibleProvider
from app.config import settings
from app.main import app
from app.services import ai_service

ZHIPU_BASE = "https://open.bigmodel.cn/api/paas/v4/"
ZHIPU_CHAT_URL = ZHIPU_BASE + "chat/completions"

client = TestClient(app)


# --------------------------------------------------------------------------
# 假 HTTP 客户端
# --------------------------------------------------------------------------
class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        if self._payload is None:
            raise ValueError("no json body")
        return self._payload


class FakeClient:
    def __init__(self, response=None, error=None):
        self._response = response
        self._error = error
        self.calls = []

    def post(self, url, json=None, headers=None):
        self.calls.append({"url": url, "json": json, "headers": headers})
        if self._error is not None:
            raise self._error
        return self._response

    def close(self):
        return None


class FakeStreamResponse:
    def __init__(self, lines, status_code=200):
        self._lines = lines
        self.status_code = status_code

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return b""

    def iter_lines(self):
        yield from self._lines

    def json(self):
        raise ValueError("no json body")


class FakeStreamClient:
    def __init__(self, response):
        self._response = response

    def stream(self, method, url, json=None, headers=None):
        return self._response

    def close(self):
        return None


def make_provider(**kwargs):
    kwargs.setdefault("base_url", ZHIPU_BASE)
    kwargs.setdefault("api_key", "test-key")
    kwargs.setdefault("model", "glm-4.7-flash")
    return OpenAICompatibleProvider("zhipu", **kwargs)


def ok_body(text='{"fundamental_change": "ok"}'):
    return {
        "model": "glm-4.7-flash",
        "choices": [{"message": {"role": "assistant", "content": text}}],
        "usage": {"prompt_tokens": 11, "completion_tokens": 22, "total_tokens": 33},
    }


# --------------------------------------------------------------------------
# Provider:配置与白名单
# --------------------------------------------------------------------------
def test_missing_api_key_raises_config_error():
    provider = make_provider(api_key="")
    with pytest.raises(LLMConfigError) as excinfo:
        provider.chat([{"role": "user", "content": "hi"}])
    assert excinfo.value.code == "missing_config"


def test_paid_model_is_rejected():
    provider = make_provider(model="glm-4.7-flashx")
    with pytest.raises(LLMModelNotAllowedError) as excinfo:
        provider.chat([{"role": "user", "content": "hi"}])
    assert excinfo.value.code == "model_not_allowed"
    assert "glm-4.7-flashx" in excinfo.value.message


def test_model_outside_whitelist_is_rejected():
    provider = make_provider(model="gpt-4o")
    with pytest.raises(LLMModelNotAllowedError):
        provider.chat([{"role": "user", "content": "hi"}])


def test_request_uses_zhipu_endpoint_not_openai():
    fake = FakeClient(response=FakeResponse(200, ok_body()))
    provider = make_provider(client_factory=lambda: fake)
    provider.chat([{"role": "user", "content": "hi"}])
    assert fake.calls[0]["url"] == ZHIPU_CHAT_URL
    assert "api.openai.com" not in fake.calls[0]["url"]
    assert fake.calls[0]["headers"]["Authorization"] == "Bearer test-key"


def test_payload_matches_glm_parameters():
    fake = FakeClient(response=FakeResponse(200, ok_body()))
    provider = make_provider(client_factory=lambda: fake, temperature=0.0, max_tokens=64)
    provider.chat([{"role": "user", "content": "hi"}])
    payload = fake.calls[0]["json"]
    assert payload["model"] == "glm-4.7-flash"
    assert payload["stream"] is False
    # GLM 的 temperature 范围是 (0, 1],0 会被纠正为合法值
    assert 0 < payload["temperature"] <= 1
    assert payload["max_tokens"] == 64


def test_status_reports_missing_key():
    info = make_provider(api_key="").status()
    assert info["configured"] is False
    assert info["reason"]["code"] == "missing_config"
    assert info["model"] == "glm-4.7-flash"


# --------------------------------------------------------------------------
# Provider:错误映射
# --------------------------------------------------------------------------
def test_auth_failure_maps_to_auth_error():
    fake = FakeClient(response=FakeResponse(401, {"error": {"message": "invalid api key"}}))
    with pytest.raises(LLMAuthError):
        make_provider(client_factory=lambda: fake).chat([{"role": "user", "content": "hi"}])


def test_rate_limit_429_maps_to_rate_limit_error():
    fake = FakeClient(response=FakeResponse(429, {"error": {"message": "too many requests"}}))
    with pytest.raises(LLMRateLimitError):
        make_provider(client_factory=lambda: fake).chat([{"role": "user", "content": "hi"}])


def test_quota_429_maps_to_quota_error():
    fake = FakeClient(response=FakeResponse(429, {"error": {"message": "账户余额不足，请充值"}}))
    with pytest.raises(LLMQuotaError):
        make_provider(client_factory=lambda: fake).chat([{"role": "user", "content": "hi"}])


def test_timeout_maps_to_timeout_error():
    fake = FakeClient(error=httpx.ConnectTimeout("timeout"))
    with pytest.raises(LLMTimeoutError):
        make_provider(client_factory=lambda: fake).chat([{"role": "user", "content": "hi"}])


def test_empty_content_maps_to_empty_response_error():
    body = {"model": "glm-4.7-flash", "choices": [{"message": {"content": "   "}}]}
    fake = FakeClient(response=FakeResponse(200, body))
    with pytest.raises(LLMEmptyResponseError):
        make_provider(client_factory=lambda: fake).chat([{"role": "user", "content": "hi"}])


def test_upstream_500_maps_to_error():
    fake = FakeClient(response=FakeResponse(503, {"error": {"message": "service unavailable"}}))
    with pytest.raises(Exception) as excinfo:
        make_provider(client_factory=lambda: fake).chat([{"role": "user", "content": "hi"}])
    assert getattr(excinfo.value, "code", None) == "upstream_error"


# --------------------------------------------------------------------------
# Provider:正常响应与流式
# --------------------------------------------------------------------------
def test_normal_response_returns_text_and_usage():
    fake = FakeClient(response=FakeResponse(200, ok_body()))
    response = make_provider(client_factory=lambda: fake).chat([{"role": "user", "content": "hi"}])
    assert response.text == '{"fundamental_change": "ok"}'
    assert response.model == "glm-4.7-flash"
    assert response.usage["total_tokens"] == 33


def test_stream_chat_yields_deltas():
    lines = [
        'data: {"choices":[{"delta":{"content":"Hello"}}]}',
        "",
        'data: {"choices":[{"delta":{"content":" world"}}]}',
        "data: [DONE]",
    ]
    fake = FakeStreamClient(FakeStreamResponse(lines))
    provider = make_provider(client_factory=lambda: fake)
    assert "".join(provider.stream_chat([{"role": "user", "content": "hi"}])) == "Hello world"


# --------------------------------------------------------------------------
# ai_service
# --------------------------------------------------------------------------
class FakeProvider:
    def __init__(self, *, text="", chunks=None, usage=None, error=None, name="zhipu", model="glm-4.7-flash"):
        self.name = name
        self.model = model
        self._text = text
        self._chunks = chunks or []
        self._usage = usage
        self._error = error

    def chat(self, messages, temperature=None, max_tokens=None):
        if self._error is not None:
            raise self._error
        from app.ai.base import LLMResponse
        return LLMResponse(text=self._text, model=self.model, provider=self.name, usage=self._usage)

    def stream_chat(self, messages, temperature=None, max_tokens=None):
        if self._error is not None:
            raise self._error
        yield from self._chunks


@pytest.fixture
def fixed_context(monkeypatch):
    context = ai_service.ResearchContext(
        text="ctx",
        sources=[{"source_id": "news-1", "title": "T", "url": "https://example.com/a", "published_at": "2026-09-01"}],
        computed={"revision": 3, "previous_revision": 2, "changes": {"available": True, "changes": []}},
        missing=["estimates"],
        available={"financials": True},
    )
    monkeypatch.setattr(ai_service, "_gather_context", lambda ticker: context)
    return context


def test_research_returns_answer_usage_and_sources(monkeypatch, fixed_context):
    provider = FakeProvider(
        text=json.dumps({"fundamental_change": "revenue up", "citations": [{"source_id": "news-1", "claim": "c"}]}),
        usage={"prompt_tokens": 5, "completion_tokens": 6, "total_tokens": 11},
    )
    monkeypatch.setattr(ai_service, "get_llm_provider", lambda: provider)

    payload = ai_service.research("NVDA", "why?")

    assert payload["ok"] is True
    assert payload["ai_configured"] is True
    assert payload["model"] == "glm-4.7-flash"
    assert payload["usage"]["total_tokens"] == 11
    assert payload["sources"][0]["source_id"] == "news-1"
    assert payload["computed"]["revision"] == 3
    assert payload["answer"]["fundamental_change"] == "revenue up"


def test_research_auth_failure_reports_reason(monkeypatch, fixed_context):
    monkeypatch.setattr(ai_service, "get_llm_provider", lambda: FakeProvider(error=LLMAuthError("bad key")))
    payload = ai_service.research("NVDA", "why?")
    assert payload["ok"] is False
    assert payload["error"]["code"] == "auth_failed"
    assert payload["ai_configured"] is True


def test_research_config_failure_marks_unconfigured(monkeypatch, fixed_context):
    monkeypatch.setattr(ai_service, "get_llm_provider", lambda: FakeProvider(error=LLMConfigError("no key")))
    payload = ai_service.research("NVDA", "why?")
    assert payload["ok"] is False
    assert payload["error"]["code"] == "missing_config"
    assert payload["ai_configured"] is False


def test_research_keeps_raw_text_when_json_invalid(monkeypatch, fixed_context):
    monkeypatch.setattr(ai_service, "get_llm_provider", lambda: FakeProvider(text="not json at all"))
    payload = ai_service.research("NVDA", "why?")
    assert payload["ok"] is True
    assert payload["answer"]["raw"] == "not json at all"
    assert payload["parse_error"]


def test_research_parses_fenced_json(monkeypatch, fixed_context):
    monkeypatch.setattr(ai_service, "get_llm_provider",
                        lambda: FakeProvider(text='```json\n{"market_sentiment": "neutral"}\n```'))
    payload = ai_service.research("NVDA", "why?")
    assert payload["answer"]["market_sentiment"] == "neutral"


def test_research_stream_emits_status_delta_and_result(monkeypatch, fixed_context):
    provider = FakeProvider(chunks=['{"fundamental_change": ', '"up"}'])
    monkeypatch.setattr(ai_service, "get_llm_provider", lambda: provider)

    events = list(ai_service.research_stream("NVDA", "why?"))
    types = [event["type"] for event in events]

    assert types[0] == "status"
    assert types.count("delta") == 2
    assert types[-1] == "result"
    assert events[-1]["data"]["answer"]["fundamental_change"] == "up"


def test_research_stream_reports_errors(monkeypatch, fixed_context):
    monkeypatch.setattr(ai_service, "get_llm_provider", lambda: FakeProvider(error=LLMRateLimitError("429")))
    events = list(ai_service.research_stream("NVDA", "why?"))
    assert events[-1]["type"] == "error"
    assert events[-1]["data"]["error"]["code"] == "rate_limited"


def test_unsupported_provider_is_reported(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "claude")
    info = ai_service.provider_status()
    assert info["configured"] is False
    assert info["reason"]["code"] == "unsupported_provider"


def test_provider_status_for_zhipu_without_key(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "zhipu")
    monkeypatch.setattr(settings, "llm_api_key", "")
    info = ai_service.provider_status()
    assert info["provider"] == "zhipu"
    assert info["model"] == "glm-4.7-flash"
    assert info["configured"] is False
    assert info["reason"]["code"] == "missing_config"
    assert "glm-4.7-flash" in info["free_models"]


# --------------------------------------------------------------------------
# 配置加载:项目根目录 .env
# --------------------------------------------------------------------------
def test_env_file_covers_project_root():
    from app import config

    root_env = Path(config._ENV_FILES[0])
    project_root = Path(config.__file__).resolve().parents[2]

    assert root_env == project_root / ".env"
    assert config._ENV_FILES[1] == ".env"


def test_settings_expose_unified_llm_fields():
    for field in ("llm_provider", "llm_base_url", "llm_model", "llm_api_key", "llm_timeout_seconds"):
        assert hasattr(settings, field)


# --------------------------------------------------------------------------
# API
# --------------------------------------------------------------------------
def test_ai_status_endpoint(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "zhipu")
    monkeypatch.setattr(settings, "llm_api_key", "")
    response = client.get("/api/ai/status")
    assert response.status_code == 200
    data = response.json()
    assert data["provider"] == "zhipu"
    assert data["model"] == "glm-4.7-flash"
    assert data["configured"] is False
    assert data["reason"]["code"] == "missing_config"


def test_ai_research_endpoint_reports_unconfigured(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "mock")
    response = client.post("/api/ai/research", json={"ticker": "NVDA", "question": "why?"})
    assert response.status_code == 200
    data = response.json()
    assert data["ai_configured"] is False
    assert data["ok"] is False
    assert data["error"]["code"] == "missing_config"


def test_system_providers_exposes_model(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "zhipu")
    monkeypatch.setattr(settings, "llm_api_key", "")
    response = client.get("/api/system/providers")
    assert response.status_code == 200
    data = response.json()
    assert data["llm_provider"] == "zhipu"
    assert data["llm_model"] == "glm-4.7-flash"
    assert data["llm_configured"] is False
    assert "glm-4.7-flash" in data["llm_free_models"]
