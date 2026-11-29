"""P3 X 监控:分类 / 情绪 / 来源评分 / 分析管线 / API 测试。"""
from __future__ import annotations

import pytest

from app.x_analyze import (
    classify_topic,
    analyze_sentiment,
    source_score,
    infer_category,
    detect_event,
    analyze_dcf_impact,
    analyze_post,
)
from app.services import x_service
from app.providers.x import MockXProvider


# ---------- 分类 ----------

def test_classify_topic_product_launch():
    assert classify_topic("NVIDIA announced the official launch of its new GPU today") == "product_launch"


def test_classify_topic_margin():
    assert classify_topic("gross margin pressure from ramp costs") == "margin"


def test_classify_topic_earnings():
    assert classify_topic("Q1 results beat estimates") == "earnings"


def test_classify_topic_fallback_sentiment():
    assert classify_topic("just some random chatter") == "sentiment"


# ---------- 情绪 ----------

def test_sentiment_positive():
    res = analyze_sentiment("strong growth, record demand, beat expectations")
    assert res["label"] == "positive"


def test_sentiment_negative():
    res = analyze_sentiment("weak guidance, margin pressure, risk of decline")
    assert res["label"] == "negative"


def test_sentiment_neutral():
    res = analyze_sentiment("the stock is trading")
    assert res["label"] == "neutral"


# ---------- 来源评分 ----------

def test_source_score_company():
    assert source_score(True, 5000000, "nvidia", "company") == 100


def test_source_score_anonymous_low():
    assert source_score(False, 15, "anon", "anonymous") < 30


def test_source_score_verified_bonus():
    assert source_score(True, 200000, "analyst_jason", "analyst") >= 85


def test_infer_category_company_handle():
    assert infer_category(True, 5000000, "nvidia") == "company"


def test_infer_category_anonymous():
    assert infer_category(False, 10, "xx") == "anonymous"


# ---------- 事件检测 ----------

def test_detect_event_earnings():
    ev = detect_event("Q1 results reported, strong beat")
    assert ev is not None
    assert ev["event_type"] == "earnings"


def test_detect_event_none():
    assert detect_event("lorem ipsum dolor sit amet") is None


# ---------- DCF Impact ----------

def test_dcf_impact_revenue():
    imp = analyze_dcf_impact("strong demand, hyperscaler growth continues", "revenue_growth", "positive")
    assert imp is not None
    assert imp["requires_apply"] is True
    assert imp["assumptions"][0]["assumption"] == "revenue_cagr"
    assert imp["assumptions"][0]["direction"] == "up"


def test_dcf_impact_none_when_irrelevant():
    imp = analyze_dcf_impact("just a nice weather day", "sentiment", "neutral")
    assert imp is None


# ---------- analyze_post 集成 ----------

def test_analyze_post_full():
    post = {
        "text": "Raising NVDA estimates after strong data center commentary.",
        "author": {"verified": True, "followers": 180000, "handle": "analyst_jason", "category": "analyst"},
    }
    res = analyze_post(post)
    assert "topic" in res
    assert res["source_score"] >= 80
    assert res["requires_apply"] is True
    assert res["sentiment"] in ("positive", "neutral", "negative")


# ---------- MockXProvider ----------

def test_mock_provider_marks_demo():
    provider = MockXProvider()
    posts = provider.get_recent_posts("$NVDA")
    assert len(posts) > 0
    for p in posts:
        assert p["is_demo"] is True
        assert "demo_warning" in p


def test_mock_provider_not_configured():
    provider = MockXProvider()
    assert provider.is_configured() is False


# ---------- x_service ----------

def test_service_get_posts_demo():
    res = x_service.get_posts("NVDA")
    assert res["data_available"] is True
    assert res["is_demo"] is True
    assert len(res["posts"]) > 0
    # 每条都带分析字段
    p = res["posts"][0]
    assert "topic" in p and "sentiment" in p and "source_score" in p


def test_service_get_summary():
    res = x_service.get_summary("NVDA")
    assert res["data_available"] is True
    assert "summary" in res
    assert res["aggregate"]["total_posts"] > 0
    assert set(["positive", "neutral", "negative"]).issubset(res["aggregate"]["sentiment_dist"].keys())


def test_service_get_events():
    res = x_service.get_events("NVDA")
    assert res["data_available"] is True
    # 至少检测到事件
    assert len(res["events"]) > 0


def test_service_get_dcf_impacts():
    res = x_service.get_dcf_impacts("NVDA")
    assert res["data_available"] is True
    assert len(res["impacts"]) > 0
    assert res["impacts"][0]["impact"]["requires_apply"] is True


def test_service_apply_impact():
    impact = {"assumptions": [{"assumption": "revenue_cagr", "direction": "up"}]}
    res = x_service.apply_impact("NVDA", impact)
    assert res["applied"] is True
    assert len(res["assumptions"]) == 1


def test_service_unknown_ticker_empty():
    res = x_service.get_posts("ZZZZ")
    assert res["data_available"] is False


def test_x_summary_parses_fenced_json(monkeypatch):
    from app.services import x_service

    class Provider:
        name = "zhipu"
        def complete_json(self, sys, usr):
            return """```json
{"what_changed": "Analysts discussed a product launch.", "sentiment_summary": "Mixed.", "narrative_vs_reality": "Data unavailable.", "data_unavailable_fields": []}
```"""

    monkeypatch.setattr(x_service, "get_posts", lambda ticker: {
        "configured": True, "is_demo": False, "data_available": True,
        "provider": "x_api", "posts": [{"source_score": 80, "sentiment": "neutral", "text": "product launch tomorrow"}],
        "stale": False, "as_of": None,
    })
    monkeypatch.setattr(x_service, "get_llm_provider", lambda: Provider())
    result = x_service.get_summary("NVDA")
    assert result["data_available"] is True
    assert result["ai_configured"] is True
    assert result["summary"] == "Analysts discussed a product launch."


def test_parse_llm_json_object_strips_fences():
    from app.ai.parse_json import parse_llm_json_object
    parsed, err = parse_llm_json_object("```json\n{\"what_changed\": \"ok\"}\n```")
    assert err is None
    assert parsed["what_changed"] == "ok"
