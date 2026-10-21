"""Ticker-specific news with dated, source-grounded extractive briefings."""
from __future__ import annotations

import hashlib
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urlencode, urlsplit
from xml.etree import ElementTree as ET

import httpx

from app.services import cache

_NAMES = {
    "NVDA": ("NVIDIA", "英伟达"), "AMD": ("Advanced Micro Devices", "AMD"),
    "AVGO": ("Broadcom", "博通"), "MU": ("Micron", "美光"),
    "TSM": ("TSMC", "台积电"), "ARM": ("Arm Holdings", "安谋"),
    "AAPL": ("Apple", "苹果公司"), "MSFT": ("Microsoft", "微软"),
    "GOOG": ("Alphabet", "谷歌"), "GOOGL": ("Alphabet", "谷歌"),
    "TSLA": ("Tesla", "特斯拉"), "BRK.B": ("Berkshire Hathaway", "伯克希尔"),
    "PDD": ("PDD Holdings", "拼多多"), "GLW": ("Corning", "康宁"),
    "MRVL": ("Marvell", "迈威尔"), "AMZN": ("Amazon", "亚马逊"),
    "META": ("Meta Platforms", "Meta"), "NFLX": ("Netflix", "奈飞"),
    "INTC": ("Intel", "英特尔"), "QCOM": ("Qualcomm", "高通"),
    "TXN": ("Texas Instruments", "德州仪器"), "CRM": ("Salesforce", "赛富时"),
    "ORCL": ("Oracle", "甲骨文"), "ADBE": ("Adobe", "Adobe"),
    "SHOP": ("Shopify", "Shopify"), "SAP": ("SAP", "SAP"),
}
_RULES = [
    ("业绩与指引", r"earnings|guidance|outlook|revenue|profit|eps|财报|业绩|指引|营收|利润", "high", ["收入增长", "利润率"], "核对披露期间、实际业绩与管理层指引，再评估收入和利润率假设。"),
    ("监管与风险", r"export|restriction|ban\b|regulat|antitrust|lawsuit|tariff|出口|限制|禁令|监管|诉讼|关税", "high", ["收入增长", "风险溢价"], "核对政策生效日期、适用产品和收入敞口。"),
    ("资本与投资", r"capex|capital expenditure|acqui|merger|buyback|dividend|\bdeal\b|invests?\b|investment|资本开支|收购|并购|回购|分红|投资", "high", ["资本开支", "净债务", "股数"], "区分已承诺支出与计划金额，并核对现金、债务及股本影响。"),
    ("产品与需求", r"launch|product|shipment|demand|order|supply|chip|产品|发布|出货|需求|订单|供应|芯片", "medium", ["收入增长", "利润率"], "关注交付时间、订单兑现和成本变化，避免把发布计划直接计入收入。"),
    ("管理层动态", r"\bceo\b|\bcfo\b|interview|executive|management|管理层|访谈|首席|高管", "medium", ["管理层预期"], "核对原始访谈与业绩材料，区分管理层预期和记者推测。"),
    ("机构观点", r"analyst|target price|price target|upgrade|downgrade|rating|分析师|目标价|评级|研报", "medium", ["估值交叉验证"], "机构目标价属于外部观点，需要对照其假设与本地模型。"),
]
_POLL_SECONDS = 300
_HEADERS = {"User-Agent": "Mozilla/5.0 Bread-terminal/1.0", "Accept": "application/rss+xml, application/xml, text/xml"}


class _PlainText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.hidden += 1
        if tag in {"p", "br", "li"}:
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.hidden = max(0, self.hidden - 1)
        if tag in {"p", "li", "a"}:
            self.parts.append(" ")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def plain_text(value):
    parser = _PlainText()
    parser.feed(value or "")
    return re.sub(r"\s+", " ", "".join(parser.parts)).strip()


def normalized_ticker(value):
    ticker = value.strip().upper().replace("BRK_B", "BRK.B").replace("BRK-B", "BRK.B")
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9.\-]{0,15}", ticker):
        raise ValueError("Invalid ticker")
    return ticker


def _date(value):
    try:
        stamp = parsedate_to_datetime(value)
    except (ValueError, TypeError, IndexError):
        try:
            stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return None
    return stamp.replace(tzinfo=timezone.utc) if stamp.tzinfo is None else stamp.astimezone(timezone.utc)


def _url(value):
    parts = urlsplit(value or "")
    return value if parts.scheme in {"http", "https"} and parts.hostname and not parts.username else None


def _key(text):
    return re.sub(r"[\W_]+", "", text.casefold())


def parse_feed(raw, provider, ticker, now, days):
    root = ET.fromstring(raw)
    output = []
    aliases = _NAMES.get(ticker, (ticker, ticker))
    for node in root.findall("./channel/item")[:100]:
        title = plain_text(node.findtext("title"))
        source = plain_text(node.findtext("source")) or provider
        suffix = " - " + source
        if title.endswith(suffix):
            title = title[:-len(suffix)].strip()
        description = plain_text(node.findtext("description"))
        link = _url(node.findtext("link"))
        stamp = _date(node.findtext("pubDate"))
        if not title or not link or stamp is None:
            continue
        if not now - timedelta(days=days) <= stamp <= now + timedelta(minutes=10):
            continue
        # A ticker feed can contain broad market headlines. Keep only stories
        # that mention the selected company or its whole ticker token.
        evidence = title + " " + description
        if not (any(alias.casefold() in evidence.casefold() for alias in aliases if alias != ticker)
                or re.search(r"(?<![A-Za-z0-9])" + re.escape(ticker) + r"(?![A-Za-z0-9])", evidence, re.I)):
            continue
        # Google RSS descriptions repeat the linked headline, not an article
        # body. Preserve that distinction rather than invent a fuller summary.
        if provider.startswith("Google News"):
            description = ""
        if _key(description) in {_key(title), _key(title + source)}:
            description = ""
        output.append({"title": title, "url": link, "source": source,
                       "published_at": stamp.isoformat(), "description": description,
                       "provider": provider})
    return output


def _fetch_feed(name, url, ticker, now, days):
    try:
        with httpx.Client(timeout=httpx.Timeout(5.0, connect=3.0), follow_redirects=True) as client:
            response = client.get(url, headers=_HEADERS)
            response.raise_for_status()
            if len(response.content) > 2_000_000:
                raise ValueError("RSS response too large")
        articles = parse_feed(response.content, name, ticker, now, days)
        return articles, {"name": name, "status": "ok" if articles else "empty", "count": len(articles)}
    except Exception:
        return [], {"name": name, "status": "error", "count": 0}


def _summarize(item):
    title = item["title"]
    excerpt = item["description"]
    text = title + " " + excerpt
    rule = next((r for r in _RULES if re.search(r[1], text, re.I)), None)
    category, importance, topics, note = (rule[0], rule[2], rule[3], rule[4]) if rule else (
        "市场动态", "low", [], "市场报道本身不构成财务预测调整依据。")
    sentences = re.split(r"(?<=[。！？!?])\s*|(?<=\.)\s+(?=[A-Z])", excerpt)
    ranked = sorted(enumerate(sentences), key=lambda pair: (
        -int(bool(re.search(r"\d|billion|million|guidance|revenue|profit|营收|利润|指引", pair[1], re.I))), pair[0]))
    selected = [s.strip() for _, s in sorted(ranked[:2]) if s.strip() and _key(s) != _key(title)]
    basis = "feed_excerpt" if selected else "headline"
    points = selected or [title]
    # Keep excerpts short and verbatim; this is an extractive digest, not a
    # claim to have translated or read a full article behind a paywall.
    points = [point[:360] + ("…" if len(point) > 360 else "") for point in points]
    return {"id": hashlib.sha256(_key(title).encode()).hexdigest()[:20],
            "title": title, "url": item["url"], "source": item["source"],
            "published_at": item["published_at"], "summary": " ".join(points),
            "summary_basis": basis, "key_points": points,
            "category": category, "importance": importance, "valuation_topics": topics,
            "review_note": note}


def _load(ticker, days):
    now = datetime.now(timezone.utc)
    name, chinese = _NAMES.get(ticker, (ticker, ticker))
    queries = [
        ("Google News 中文", {"q": f'"{chinese}" 股票 when:{days}d', "hl": "zh-CN", "gl": "CN", "ceid": "CN:zh-Hans"}),
        ("Google News English", {"q": f'("{name}" OR "{ticker}") stock when:{days}d', "hl": "en-US", "gl": "US", "ceid": "US:en"}),
    ]
    feeds = [(label, "https://news.google.com/rss/search?" + urlencode(params)) for label, params in queries]
    feeds.append(("Yahoo Finance", "https://finance.yahoo.com/rss/headline?" + urlencode({"s": ticker.replace(".", "-")})))
    with ThreadPoolExecutor(max_workers=3, thread_name_prefix="stock-news") as executor:
        results = list(executor.map(lambda feed: _fetch_feed(*feed, ticker, now, days), feeds))
    articles, sources = [], []
    for items, status in results:
        sources.append(status)
        articles.extend(items)
    articles.sort(key=lambda a: a["published_at"], reverse=True)
    seen_titles, seen_urls, unique = set(), set(), []
    for article in articles:
        key = _key(article["title"])
        if key in seen_titles or article["url"] in seen_urls:
            continue
        seen_titles.add(key)
        seen_urls.add(article["url"])
        unique.append(_summarize(article))
    payload = {"ticker": ticker, "company_name": name, "data_available": bool(unique),
               "articles": unique, "retrieved_at": now.isoformat(),
               "latest_published_at": unique[0]["published_at"] if unique else None,
               "sources": sources, "summary_method": "extractive", "stale": False,
               "message": None if unique else "所选时间范围暂无可用新闻，请刷新或切换时间范围。"}
    if unique:
        cache.set(f"stock-news:last:{ticker}:{days}", payload, 86400)
    elif all(source["status"] == "error" for source in sources):
        previous = cache.get(f"stock-news:last:{ticker}:{days}")
        if previous:
            # A failed refresh may retain still-relevant stories, but cannot
            # change their original fetch date or pretend the data is fresh.
            relevant = [a for a in previous["articles"] if _date(a["published_at"]) >= now - timedelta(days=days)]
            if relevant:
                payload = {**previous, "articles": relevant, "stale": True, "sources": sources,
                           "message": "刷新失败，暂时显示上次成功获取的新闻。"}
    return payload


def get_stock_news(ticker, days=7, limit=30, refresh=False):
    ticker = normalized_ticker(ticker)
    if days not in {7, 30}:
        raise ValueError("days must be 7 or 30")
    key = f"stock-news:v1:{ticker}:{days}"
    if refresh:
        cache.delete(key)
    payload = cache.get_or_set(key, _POLL_SECONDS, lambda: _load(ticker, days))
    articles = payload["articles"][:max(1, min(60, limit))]
    # News is always ordered by publication time. The brief highlights recent
    # financially material stories and keeps a source link for each point.
    weights = {"high": 3, "medium": 2, "low": 1}
    featured = sorted(articles[:20], key=lambda a: (weights[a["importance"]], a["published_at"]), reverse=True)[:4]
    highlights = [{"article_id": a["id"], "text": a["summary"], "source": a["source"],
                   "url": a["url"], "published_at": a["published_at"]} for a in featured]
    return {**payload, "articles": articles, "highlights": highlights}
