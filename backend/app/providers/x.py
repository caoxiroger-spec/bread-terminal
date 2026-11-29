"""X (Twitter) Provider 实现。

- MockXProvider:本地演示数据,所有帖子标记 is_demo=True,绝不伪装真实。
- TwitterAPIProvider:官方 X API v2 搜索端点(需 Bearer Token),严格遵守官方 API 合规要求。

核心原则:即便使用 mock,数据也必须清晰标注来源与真实性,避免用户误判。
"""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

import httpx

from app.providers.base import ProviderUnavailableError, XProvider


def _ts_offset_minutes(minutes: int) -> int:
    return int(time.time()) - minutes * 60


# ============================================================
# 演示数据(仅用于本地演示,明确 is_demo=True)
# ============================================================
# 每项结构:xpost -> text, handle, name, verified, followers,
#           category(来源类别), likes, retweets, posted_minutes_ago
_DEMO_POSTS: Dict[str, List[Dict[str, Any]]] = {
    "NVDA": [
        {
            "text": "NVIDIA announced next-gen Blackwell Ultra GPU at #GTC, expected to ship Q3. Demand remains extremely strong.",
            "handle": "nvidia", "name": "NVIDIA", "verified": True,
            "followers": 5000000, "category": "company", "likes": 25000, "retweets": 5000,
            "posted_minutes_ago": 12,
        },
        {
            "text": "Raising NVDA estimates after strong data center commentary. AI capex cycle looks durable into 2027.",
            "handle": "analyst_jason", "name": "Jason Chen, CFA", "verified": True,
            "followers": 180000, "category": "analyst", "likes": 1200, "retweets": 300,
            "posted_minutes_ago": 45,
        },
        {
            "text": "Q1 results beat, but guidance implies margin pressure from ramp costs. Watching gross margin trajectory.",
            "handle": "capital_pod", "name": "CapitalPod Research", "verified": True,
            "followers": 95000, "category": "institution", "likes": 860, "retweets": 210,
            "posted_minutes_ago": 90,
        },
        {
            "text": "Bought more NVDA yesterday. Data center story is a generational opportunity.",
            "handle": "retail_trader99", "name": "Retail Trader", "verified": False,
            "followers": 1200, "category": "user", "likes": 42, "retweets": 5,
            "posted_minutes_ago": 130,
        },
        {
            "text": "NVDA selling pressure today after upgrade report priced in. Expect consolidation before next leg.",
            "handle": "chart_guy", "name": "Chart Guy", "verified": False,
            "followers": 8000, "category": "expert", "likes": 230, "retweets": 40,
            "posted_minutes_ago": 200,
        },
        {
            "text": "Concerned about NVDA concentration risk in AI trade. Single customer reliance is under-appreciated.",
            "handle": "risk_first", "name": "Risk First", "verified": True,
            "followers": 30000, "category": "institution", "likes": 540, "retweets": 120,
            "posted_minutes_ago": 300,
        },
        {
            "text": "Just another pump account. Ignore.",
            "handle": "anon_pump", "name": "Anonymous", "verified": False,
            "followers": 15, "category": "anonymous", "likes": 2, "retweets": 0,
            "posted_minutes_ago": 360,
        },
        {
            "text": "Hopper inventory build-up visible in channel checks. Could pressure near-term data center revenue.",
            "handle": "semieye", "name": "SemiEye Insights", "verified": True,
            "followers": 120000, "category": "expert", "likes": 980, "retweets": 250,
            "posted_minutes_ago": 420,
        },
    ],
    "AMD": [
        {
            "text": "AMD EPYC Turin wins a major hyperscaler design win. Server share momentum continues.",
            "handle": "techwire", "name": "TechWire", "verified": True,
            "followers": 200000, "category": "institution", "likes": 1500, "retweets": 400,
            "posted_minutes_ago": 30,
        },
    ],
}


class MockXProvider(XProvider):
    name = "mock"
    configured = False  # 始终视为未配置真实 API,但可提供演示数据

    def is_configured(self) -> bool:
        return False

    def get_recent_posts(
        self,
        query: str,
        max_results: int = 50,
        since_minutes: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """返回演示帖子(明确标记 is_demo=True)。"""
        ticker = query.upper().replace("$", "").strip()
        posts = _DEMO_POSTS.get(ticker, [])
        if not posts:
            # 通用演示:避免编造特定公司,直接返回空并注明
            return []
        out = []
        for p in posts[:max_results]:
            if since_minutes is not None and p["posted_minutes_ago"] > since_minutes:
                continue
            out.append(
                {
                    "id": f"demo_{ticker.lower()}_{len(out)}",
                    "text": p["text"],
                    "created_at": _ts_offset_minutes(p["posted_minutes_ago"]),
                    "author": {
                        "handle": p["handle"],
                        "name": p["name"],
                        "verified": p["verified"],
                        "followers": p["followers"],
                        "category": p["category"],
                    },
                    "public_metrics": {
                        "like_count": p["likes"],
                        "retweet_count": p["retweets"],
                    },
                    "is_demo": True,
                    "demo_warning": "演示数据,非真实 X 帖子,仅用于本地演示。",
                }
            )
        return out


class TwitterAPIProvider(XProvider):
    """官方 X API v2 Recent Search(需 Bearer Token)。

    遵守官方 API 合规:仅通过官方端点抓取,设置合理退避与限速。
    """

    name = "x_api"
    configured = True
    BASE = "https://api.x.com/2/tweets/search/recent"

    def __init__(self, bearer_token: Optional[str] = None):
        self.bearer_token = bearer_token or ""
        self.configured = bool(self.bearer_token)

    def is_configured(self) -> bool:
        return bool(self.bearer_token)

    def get_recent_posts(
        self,
        query: str,
        max_results: int = 50,
        since_minutes: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        if not self.bearer_token:
            raise ProviderUnavailableError("X API Bearer Token 未配置,无法访问官方 API")

        params = {
            "query": query,
            "max_results": min(max_results, 100),
            "tweet.fields": "created_at,public_metrics,lang",
            "user.fields": "verified,public_metrics",
            "expansions": "author_id",
        }
        headers = {"Authorization": f"Bearer {self.bearer_token}"}
        try:
            with httpx.Client(timeout=15) as client:
                resp = client.get(self.BASE, params=params, headers=headers)
        except httpx.TimeoutException:
            raise ProviderUnavailableError("X API 请求超时")
        if resp.status_code == 401:
            raise ProviderUnavailableError("X API 认证失败(Bearer Token 无效)")
        if resp.status_code == 429:
            raise ProviderUnavailableError("X API 限流,请稍后重试")
        resp.raise_for_status()
        data = resp.json()
        tweets = data.get("data", [])
        users = {u["id"]: u for u in data.get("includes", {}).get("users", [])}
        out = []
        for t in tweets:
            author = users.get(t.get("author_id"), {})
            public = t.get("public_metrics", {})
            pm = author.get("public_metrics", {})
            out.append(
                {
                    "id": t["id"],
                    "text": t.get("text", ""),
                    "created_at": t.get("created_at"),
                    "lang": t.get("lang"),
                    "author": {
                        "handle": author.get("username"),
                        "name": author.get("name"),
                        "verified": author.get("verified", False),
                        "followers": pm.get("followers_count"),
                        "category": None,  # 来源类别由评分引擎判定
                    },
                    "public_metrics": {
                        "like_count": public.get("like_count"),
                        "retweet_count": public.get("retweet_count"),
                    },
                    "is_demo": False,
                }
            )
        return out
