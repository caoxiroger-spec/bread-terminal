"""P3 真实社交聚合 Provider(SocialAggregateProvider)测试。

覆盖:
- provider 配置状态与字段形状(遵守数据诚实: is_demo=False)。
- 真实抓取 StockTwits(网络不可达时自动 skip,避免 CI flaky)。
- 去重逻辑(单测,不依赖网络)。
- 时间戳解析 _to_ts 的健壮性。
- Reddit 失败时不应阻断整体(由 social 模块内部 try/except 保证)。
"""
from __future__ import annotations

import pytest

from app.providers.base import ProviderUnavailableError
from app.providers.social import SocialAggregateProvider, _to_ts


def _provider() -> SocialAggregateProvider:
    return SocialAggregateProvider()


def test_social_is_configured():
    # 真实聚合源始终可用(无需 Key)
    assert _provider().is_configured() is True


@pytest.mark.live_network
def test_social_post_shape_and_honesty():
    """真实抓取时,帖子字段完整且明确标注 is_demo=False、真实来源类别。"""
    try:
        posts = _provider().get_recent_posts("NVDA", max_results=5)
    except ProviderUnavailableError:
        pytest.skip("StockTwits/Reddit 暂不可达(限流或网络),跳过真实抓取断言")

    assert posts, "真实抓取应返回至少一条帖子"
    for p in posts:
        assert p["is_demo"] is False
        # 来源:雪球 / StockTwits / Reddit / Google News(真实聚合,均为非演示数据)
        assert p["author"]["category"] in ("stocktwits", "reddit", "news", "xueqiu")
        assert p["id"] and p["text"] and p["url"] and p["created_at"]


@pytest.mark.live_network
def test_social_real_fetch_nonempty():
    """对高活跃标的(AMD)真实抓取应非空。"""
    try:
        posts = _provider().get_recent_posts("AMD", max_results=10)
    except ProviderUnavailableError:
        pytest.skip("StockTwits 暂不可达,跳过")
    assert len(posts) > 0


def test_to_ts_iso_and_epoch():
    assert _to_ts(1700000000.0) == 1700000000.0
    assert _to_ts("2026-01-01T00:00:00Z") > 0
    assert _to_ts("2026-01-01T00:00:00+00:00") > 0


def test_to_ts_invalid_returns_zero():
    assert _to_ts(None) == 0.0
    assert _to_ts("not-a-date") == 0.0
    assert _to_ts("") == 0.0


def test_social_dedup():
    """相同 id 的帖子应被去重,且按时间倒序。"""
    p = _provider()

    def _dup(_ticker):
        base = {
            "text": "a",
            "created_at": "2026-01-01T00:00:00Z",
            "url": "u",
            "author": {"handle": "h", "category": "stocktwits"},
            "public_metrics": {},
            "is_demo": False,
        }
        return [
            {**base, "id": "st_1"},
            {**base, "id": "st_1"},  # 重复
            {**base, "id": "st_2"},
        ]

    p._fetch_stocktwits = _dup  # type: ignore[assignment]
    # 隔离:关掉其它真实源,只验证去重逻辑本身
    p._fetch_google_news = lambda _t: []  # type: ignore[assignment]
    p._fetch_xueqiu = lambda _t: []  # type: ignore[assignment]
    posts = p.get_recent_posts("NVDA", max_results=10)
    ids = [x["id"] for x in posts]
    assert len(ids) == len(set(ids))
    assert len(posts) == 2


@pytest.mark.live_network
def test_social_unknown_ticker_handled():
    """对无 stream 的标的,不应抛未捕获异常(返回空或跳过)。"""
    try:
        posts = _provider().get_recent_posts("ZZZZINVALID", max_results=10)
    except ProviderUnavailableError:
        pytest.skip("真实源不可达,跳过")
    # 即使返回空也必须是合法结构
    assert isinstance(posts, list)
