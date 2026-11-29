"""Public-source memory industry desk. No LLM, credentials, or workbook writes.

A source succeeds independently. Atomic on-disk snapshots retain last-good rows,
original quote dates and bounded price history. Never bypasses login/paywalls.
"""

from __future__ import annotations

import copy
import hashlib
import json
import logging
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode, urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from app.config import settings
from app.utils import safe_xml

log = logging.getLogger(__name__)
CACHE_PATH = settings.resolved_data_dir() / "storage_sector.json"
LOCK = threading.RLock()
MIN_INTERVAL = 90  # coalesces double-clicks/manual refresh; never queues concurrent runs
_state: dict | None = None
_aggregate: dict | None = None
_running = False
_stop = threading.Event()

UNIVERSE = [
    ("设备材料", "AMAT", "应用材料"),
    ("设备材料", "LRCX", "泛林"),
    ("设备材料", "8035.T", "东京电子 TEL"),
    ("设备材料", "ASML", "ASML"),
    ("设备材料", "7735.T", "SCREEN"),
    ("设备材料", "3436.T", "SUMCO 硅片"),
    ("设备材料", "4063.T", "信越化学 硅片"),
    ("存储原厂", "MU", "美光"),
    ("存储原厂", "000660.KS", "SK海力士"),
    ("存储原厂", "005930.KS", "三星"),
    ("存储原厂", "285A.T", "铠侠"),
    ("存储原厂", "SNDK", "SanDisk"),
    ("存储原厂", "2408.TW", "南亚科技"),
    ("存储原厂", "CXMT", "长鑫 非上市"),
    ("存储原厂", "YMTC", "长江存储 非上市"),
    ("主控模组分销", "8299.TW", "群联"),
    ("主控模组分销", "SIMO", "慧荣"),
    ("主控模组分销", "688008.SS", "澜起"),
    ("主控模组分销", "301308.SZ", "江波龙"),
    ("主控模组分销", "3260.TW", "威刚"),
    ("主控模组分销", "688525.SS", "佰维"),
    ("主控模组分销", "001309.SZ", "德明利"),
    ("主控模组分销", "300475.SZ", "香农芯创"),
    ("封装测试", "3711.TW", "日月光"),
    ("封装测试", "AMKR", "安靠"),
    ("封装测试", "600584.SS", "长电科技"),
    ("封装测试", "6239.TW", "力成"),
    ("下游需求", "NVDA", "英伟达"),
    ("下游需求", "MSFT", "微软云"),
    ("下游需求", "AMZN", "亚马逊云"),
    ("下游需求", "GOOGL", "谷歌云"),
    ("下游需求", "AAPL", "苹果 手机PC"),
    ("下游需求", "DELL", "戴尔 PC服务器"),
    ("下游需求", "1810.HK", "小米 手机汽车"),
    ("下游需求", "0992.HK", "联想 PC"),
]
MEMORY = re.compile(
    r"\b(?:DRAM|NAND|HBM\w*|DDR[345]\w*|LPDDR\w*|SSD\w*|memory|flash|storage|wafer|data.center|server)\b|存储|存儲|闪存|閃存|内存|記憶體|海力士|美光|铠侠|鎧俠|长鑫|长江存储|江波龙|佰维|德明利|群联|群聯|威刚|威剛|慧荣|慧榮|澜起|香农",
    re.I,
)
GUIDANCE = re.compile(
    r"outlook|looking ahead|plans to|guidance|expect(?:s|ed)?|forecast|指引|展望|预计|預期", re.I
)
RESULT = re.compile(
    r"financial results|earnings|quarter.*results|3Q26|2Q26|1Q26|4Q25|业绩|業績|财报|財報|营收|營收",
    re.I,
)


def now():
    return datetime.now(timezone.utc).isoformat()


def key(*values):
    return hashlib.sha256("|".join(map(str, values)).encode()).hexdigest()[:24]


def plain(text):
    return " ".join(BeautifulSoup(text or "", "html.parser").get_text(" ", strip=True).split())


def safe_url(url):
    return url if urlparse(url).scheme in ("http", "https") else ""


def parse_date(value):
    if not value:
        return None
    try:
        return parsedate_to_datetime(value).astimezone(timezone.utc).isoformat()
    except (ValueError, TypeError, OverflowError):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).isoformat()
        except ValueError:
            return None


def period(text):
    m = re.search(
        r"(?:fiscal\s+)?(?:[1-4]Q(?:20)?[0-9]{2}|Q[1-4]\s*(?:FY)?\s*20\d{2}|(?:first|second|third|fourth)\s+quarter(?:\s+of)?\s+(?:fiscal\s+)?20\d{2}|20\d{2}年[一二三四1234]季度)",
        text,
        re.I,
    )
    return m.group(0) if m else None


def item(
    source,
    title,
    url,
    published=None,
    category="产业事件",
    body="",
    company=None,
    stage=None,
    basis=None,
):
    return dict(
        id=key(
            url,
            category,
            plain(title),
            period(plain(body) if category == "管理层指引" else title + " " + plain(body)) or "",
            company or source.get("company", ""),
        ),
        source=source["id"],
        source_name=source["name"],
        title=plain(title),
        url=safe_url(url),
        published_at=published,
        collected_at=now(),
        category=category,
        body=plain(body)[:1600],
        company=company or source.get("company", ""),
        stage=stage or source.get("stage", "产业链"),
        evidence=basis or ("官方原文" if source.get("official") else "新闻线索/机构观点"),
        report_period=period(plain(body))
        if category == "管理层指引"
        else period(title + " " + plain(body)),
        release_report_period=period(title) if category == "管理层指引" else None,
    )


def num(value):
    v = re.sub(r"[$%,\s]", "", value)
    if v.startswith("+"):
        v = v[1:]
    return float(v) if re.fullmatch(r"-?\d+(?:\.\d+)?", v) else None


def parse_cfm(html, source):
    soup = BeautifulSoup(html, "html.parser")
    _text = soup.get_text(" ", strip=True)
    table = soup.select_one("table.price-table")
    if not table:
        raise ValueError("公开价表未提供（可能需登录/结构变化），未绕过限制")
    # Price heading precedes the table; never use a date from a news link/footer.
    prefix = str(soup).split(str(table), 1)[0]
    dates = re.findall(r"20\d{2}-\d{2}-\d{2}\s+\d{2}:\d{2}", plain(prefix))
    quoted = dates[-1].replace(" ", "T") + ":00+08:00" if dates else None
    headers = [c.get_text(" ", strip=True) for c in table.select("thead th")]
    weekly = "上周价" in headers
    monthly = len(headers) > 4 and "月价格" in headers[1]
    rows = []
    for tr in table.select("tbody tr"):
        cells = [c.get_text(" ", strip=True) for c in tr.select("th,td")]
        if len(cells) < 7 or num(cells[1]) is None:
            continue
        rows.append(
            dict(
                id=key(source["id"], cells[0]),
                source=source["id"],
                source_name=source["name"],
                category=source["category"],
                specification=cells[0],
                price=num(cells[1]),
                currency="USD" if "$" in cells[1] else None,
                unit=source["unit"],
                change_pct=num(cells[3]),
                previous=num(cells[4]),
                comparison=(
                    f"源表：{headers[1]} 对比 {headers[4]}；涨跌幅保留原值"
                    if monthly
                    else "源表：上一个报价周；涨跌幅为源表原值"
                    if weekly
                    else "源表：前一个报价日收盘；涨跌幅为源表原值"
                ),
                raw_fields=dict(zip(headers[:7], cells[:7])),
                quoted_at=quoted,
                collected_at=now(),
                url=source["url"],
                price_kind="合约" if "合约价" in cells[0] else source.get("price_kind", "现货"),
                cadence="monthly" if monthly else "weekly" if weekly else "daily",
                unit_note=source.get("unit_note", "按源页产品计价；不同规格/来源不可拼接比较"),
            )
        )
    articles = []
    for a in soup.select("a[href]"):
        if re.match(r"/a/\d+", a["href"]) and len(a.get_text(strip=True)) > 18:
            articles.append(item(source, a.get_text(), urljoin(source["url"], a["href"])))
    if not rows:
        raise ValueError("公开价表无可解析数值；保留上次成功数据")
    return {"prices": rows, "events": articles}


def parse_dram(html, source):
    soup = BeautifulSoup(html, "html.parser")
    prices = []
    categories = {
        "DRAM Spot": "DRAM芯片",
        "Module Spot": "DRAM模组",
        "Flash Spot": "NAND成品芯片",
        "GDDR Spot": "GDDR",
        "Wafer Spot": "NAND晶圆",
        "Memory Card": "存储卡",
    }
    for tbody in soup.select("tbody[id]"):
        table = tbody.find_parent("table")
        rows = table.select("tr")
        if not rows or "Session Average" not in rows[0].get_text(" ", strip=True):
            continue
        heading = table.find_previous("table")
        heading_text = heading.get_text(" ", strip=True) if heading else ""
        cat = next((v for k, v in categories.items() if heading_text.startswith(k)), None)
        if not cat:
            continue
        m = re.search(r"([A-Z][a-z]{2})\.(\d{1,2})\s+(20\d{2})\s+(\d{2}:\d{2})", heading_text)
        quoted = (
            datetime.strptime(" ".join(m.groups()), "%b %d %Y %H:%M").isoformat() + "+08:00"
            if m
            else None
        )
        for tr in rows[1:]:
            c = [td.get_text(" ", strip=True) for td in tr.select("td")]
            if len(c) < 7 or num(c[5]) is None:
                continue
            prices.append(
                dict(
                    id=key(source["id"], cat, c[0]),
                    source=source["id"],
                    source_name=source["name"],
                    category=cat,
                    specification=c[0],
                    price=num(c[5]),
                    currency="USD",
                    unit="USD/模组" if cat == "DRAM模组" else "USD/颗（源表规格）",
                    change_pct=num(c[6]),
                    previous=None,
                    comparison="源表 Session/Average Change；基期数值未公开，不反推",
                    raw_fields=dict(
                        zip(
                            [
                                "Item",
                                "High",
                                "Low",
                                "Session High",
                                "Session Low",
                                "Session Average",
                                "Session Change",
                            ],
                            c[:7],
                        )
                    ),
                    quoted_at=quoted,
                    collected_at=now(),
                    url=source["url"],
                    price_kind="现货",
                    cadence="weekly" if "Weekly High" in rows[0].get_text() else "daily",
                    unit_note="源表 Session Average；晶圆按所列die容量报价，非整片硅晶圆",
                )
            )
    if not prices:
        raise ValueError("公开价表无可解析报价")
    return {"prices": prices}


def parse_feed(text, source):
    root = safe_xml.fromstring(text)
    events = []
    for node in root.findall(".//item")[:80]:
        title = node.findtext("title") or ""
        content = (
            node.findtext("{http://purl.org/rss/1.0/modules/content/}encoded")
            or node.findtext("description")
            or ""
        )
        # Non-memory company feeds only admit memory/AI capacity or demand related items.
        if not (
            MEMORY.search(title + " " + plain(content)[:1000])
            or (source.get("official") and RESULT.search(title))
        ):
            continue
        link = node.findtext("link") or ""
        published = parse_date(node.findtext("pubDate"))
        base = item(
            source,
            title,
            link,
            published,
            "公司新闻" if source.get("official") else "产业事件",
            content,
        )
        if not source.get("official"):
            for stage, pattern in [
                ("设备材料", r"应用材料|泛林|东京电子|SCREEN|ASML|SUMCO|硅片|刻蚀|沉积|光刻"),
                ("主控模组分销", r"群联|群聯|慧荣|慧榮|澜起|江波龙|威刚|威剛|佰维|德明利|香农"),
                ("封装测试", r"日月光|安靠|长电|力成|封装|测试"),
                ("存储原厂", r"美光|海力士|三星|铠侠|鎧俠|SanDisk|闪迪|南亚|长鑫|长江存储"),
                ("下游需求", r"英伟达|NVIDIA|云厂商|云端|手机|PC|汽车|服务器|数据中心"),
            ]:
                if re.search(pattern, title, re.I):
                    base["stage"] = stage
                    break
        events.append(base)
        if (
            source.get("official")
            and RESULT.search(title)
            and not re.search(
                r"guidance|conference call|invitation|access details|upcoming event", title, re.I
            )
        ):
            events.append(item(source, title, link, published, "业绩发布", content))
        # Guidance only from source text, never inferred from an earnings title.
        paragraphs = [
            plain(p) for p in re.split(r"</p>|<br\s*/?>|\n", content) if GUIDANCE.search(plain(p))
        ]
        if (
            source.get("official")
            and (
                RESULT.search(title)
                or re.search(r"earnings guidance|business outlook", title, re.I)
            )
            and not re.search(r"conference call|invitation|access details", title, re.I)
            and (paragraphs or "guidance" in title.lower())
        ):
            events.append(
                item(
                    source,
                    title,
                    link,
                    published,
                    "管理层指引",
                    (" ".join(paragraphs) if paragraphs else plain(content))[:1600],
                    basis="官方原文摘录（前瞻，不是实际业绩）",
                )
            )
    if root.tag != "rss" and not events:
        raise ValueError("并非可识别的公开RSS")
    return {"events": events}


def parse_kioxia(text, source):
    soup = BeautifulSoup(text, "html.parser")
    events = []
    for a in soup.select("a[href]"):
        href = urljoin(source["url"], a["href"])
        m = re.search(r"/news/(20\d{2})/(\d{8})-", href)
        title = a.get_text(" ", strip=True)
        if (
            m
            and len(title) > 15
            and (
                MEMORY.search(title)
                or re.search(r"financial|media reports|merger|rating|strategy", title, re.I)
            )
        ):
            date = datetime.strptime(m[2], "%Y%m%d").date().isoformat()
            events.append(
                item(
                    source, title, href, date, "公司公告", basis="官方新闻目录（非交易所完整公告）"
                )
            )
    if not events:
        raise ValueError("官方目录无可识别条目")
    return {"events": events[:50]}


def parse_sec(text, source):
    data = json.loads(text)
    recent = data["filings"]["recent"]
    events = []
    for i, form in enumerate(recent["form"]):
        if form not in ("10-K", "10-Q", "8-K", "6-K", "20-F"):
            continue
        date = recent["filingDate"][i]
        accession = recent["accessionNumber"][i]
        url = f"https://www.sec.gov/Archives/edgar/data/{int(data['cik'])}/{accession.replace('-', '')}/{recent['primaryDocument'][i]}"
        row = item(
            source,
            f"{source['company']} · {form} · {date}",
            url,
            date,
            "监管公告",
            f"SEC表单 {form}。报告期 {recent.get('reportDate', [''] * len(recent['form']))[i] or '未注明'}。此目录不证明8-K包含业绩或指引，点击原文核验。",
            basis="SEC官方申报目录",
        )
        row["report_period"] = recent.get("reportDate", [""] * len(recent["form"]))[i] or None
        events.append(row)
        if len(events) >= 18:
            break
    return {"events": events}


def parse_facts(text, source):
    data = json.loads(text)
    facts = data.get("facts", {}).get("us-gaap", {})
    metrics = [
        (
            ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet"],
            "收入",
        ),
        (["NetIncomeLoss"], "净利润（GAAP）"),
        (["EarningsPerShareDiluted"], "稀释每股收益（GAAP）"),
    ]
    rows = []
    for tags, label in metrics:
        tag = next((t for t in tags if t in facts), None)
        if not tag:
            continue
        for unit, values in facts[tag].get("units", {}).items():
            vals = [
                v
                for v in values
                if v.get("form") in ("10-K", "10-Q", "20-F") and v.get("start") and v.get("end")
            ]
            # Preserve duration explicitly: don't call YTD figures a standalone quarter.
            vals.sort(key=lambda v: (v["end"], v.get("filed", "")), reverse=True)
            seen = set()
            for v in vals:
                identity = (v["start"], v["end"])
                if identity in seen:
                    continue
                seen.add(identity)
                row = item(
                    source,
                    f"{source['company']} · {label} · {v['start']} — {v['end']}",
                    f"https://www.sec.gov/Archives/edgar/data/{int(data['cik'])}/{v['accn'].replace('-', '')}/{v['accn']}-index.html",
                    v.get("filed"),
                    "业绩数据",
                    basis="SEC XBRL实际业绩（非预测）",
                )
                row["id"] = key(source["id"], label, v["start"], v["end"], unit)
                row.update(
                    metric=label,
                    value=v["val"],
                    currency=unit.split("/")[0],
                    unit=unit,
                    report_period=f"{v['start']} — {v['end']}",
                    fiscal_period=v.get("fp"),
                    body=f"{tag} = {v['val']} {unit}；覆盖 {v['start']} 至 {v['end']}，不得将累计期当作单季。SEC提交日 {v.get('filed')}。",
                )
                rows.append(row)
                if len(seen) >= 2:
                    break
    if not rows:
        raise ValueError("未获取到可核验的GAAP事实")
    return {"events": rows}


def sources():
    result = []
    for ident, path, category, unit in [
        ("cfm-nand", "pricecenter/nandflash", "NAND晶圆", "USD/die（所列容量）"),
        ("cfm-ddr", "price/ddr", "DRAM芯片", "USD/颗"),
        ("cfm-ssd", "price/ssdchannel", "SSD渠道成品", "USD/块"),
        ("cfm-emmc", "price/emmc", "eMMC", "USD/颗"),
        ("cfm-ufs", "price/ufs", "UFS", "USD/颗"),
        ("cfm-lpddr", "price/lpddr", "移动DRAM", "USD/颗"),
        ("cfm-ddrchannel", "price/ddrchannel", "DRAM渠道模组", "USD/模组"),
        ("cfm-ddroem", "price/ddroem", "DRAM行业模组", "USD/模组"),
        ("cfm-ssdoem", "price/ssdoem", "SSD行业成品", "USD/块"),
        ("cfm-rdimm", "price/rdimmcontract", "服务器DRAM合约参考", "USD/模组"),
    ]:
        result.append(
            dict(
                id=ident,
                name="CFM 闪存市场 · " + category,
                url="https://www.chinaflashmarket.com/" + path,
                parser="cfm",
                category=category,
                unit=unit,
                company="产业报价",
                stage="存储原厂",
                official=False,
                price_kind="月度合约参考" if ident == "cfm-rdimm" else "现货",
                unit_note="源说明：月价反映合约趋势，月低点以CSP等大客户合约为参考，月高点为少量现货；并非统一成交价"
                if ident == "cfm-rdimm"
                else "按源页产品计价；不同规格/来源不可拼接比较",
            )
        )
    result += [
        dict(
            id="dramexchange",
            name="DRAMeXchange 公开报价",
            url="https://www.dramexchange.com/",
            parser="dram",
        ),
        dict(
            id="hynix",
            name="SK hynix Newsroom",
            url="https://news.skhynix.com/feed/",
            parser="feed",
            official=True,
            company="SK海力士",
            stage="存储原厂",
        ),
        dict(
            id="hynix-ir",
            name="SK hynix IR",
            url="https://news.skhynix.com/en/category/ir/feed/",
            parser="feed",
            official=True,
            company="SK海力士",
            stage="存储原厂",
        ),
        dict(
            id="samsung-results",
            name="Samsung 官方业绩检索RSS",
            url="https://news.samsung.com/global/feed?s=results",
            parser="feed",
            official=True,
            company="三星",
            stage="存储原厂",
        ),
        dict(
            id="samsung",
            name="Samsung Newsroom",
            url="https://news.samsung.com/global/feed",
            parser="feed",
            official=True,
            company="三星",
            stage="存储原厂",
        ),
        dict(
            id="nvidia",
            name="NVIDIA Newsroom",
            url="https://nvidianews.nvidia.com/releases.xml",
            parser="feed",
            official=True,
            company="NVDA",
            stage="下游需求",
        ),
        dict(
            id="kioxia",
            name="Kioxia 官方公告目录",
            url=f"https://www.kioxia-holdings.com/en-jp/news/{datetime.now().year}.html",
            parser="kioxia",
            official=True,
            company="铠侠",
            stage="存储原厂",
        ),
        dict(
            id="industry-rss",
            name="Google News 存储产业线索",
            url="https://news.google.com/rss/search?"
            + urlencode(
                {
                    "q": "(存储芯片 OR DRAM OR NAND OR HBM OR 长鑫 OR 长江存储 OR 江波龙 OR 群联 OR 澜起 OR 香农芯创) when:30d",
                    "hl": "zh-CN",
                    "gl": "CN",
                    "ceid": "CN:zh-Hans",
                }
            ),
            parser="feed",
            official=False,
            stage="产业链",
        ),
    ]
    for ident, stage, query in [
        (
            "upstream-rss",
            "设备材料",
            "(存储 OR DRAM OR NAND OR HBM) (应用材料 OR 泛林 OR 东京电子 OR ASML OR SCREEN OR 硅片 OR 材料 OR 设备) when:30d",
        ),
        (
            "modules-rss",
            "主控模组分销",
            "(群联 OR 慧荣 OR 澜起 OR 江波龙 OR 威刚 OR 佰维 OR 德明利 OR 香农芯创) (存储 OR DRAM OR NAND OR 内存 OR SSD) when:30d",
        ),
        (
            "packaging-rss",
            "封装测试",
            "(存储 OR HBM OR DRAM) (日月光 OR 安靠 OR 长电 OR 力成 OR 封装 OR 测试) when:30d",
        ),
        (
            "demand-rss",
            "下游需求",
            "(存储 OR DRAM OR NAND OR HBM OR SSD) (云厂商 OR 手机 OR PC OR 汽车 OR 数据中心 OR 微软 OR 亚马逊 OR 谷歌 OR 英伟达) when:30d",
        ),
    ]:
        result.append(
            dict(
                id=ident,
                name="Google News · " + stage + "线索",
                url="https://news.google.com/rss/search?"
                + urlencode({"q": query, "hl": "zh-CN", "gl": "CN", "ceid": "CN:zh-Hans"}),
                parser="feed",
                official=False,
                stage=stage,
            )
        )
    for ticker, cik, stage in [
        ("MU", "0000723125", "存储原厂"),
        ("SNDK", "0002023554", "存储原厂"),
        ("LRCX", "0000707549", "设备材料"),
        ("AMAT", "0000006951", "设备材料"),
        ("SIMO", "0001329394", "主控模组分销"),
        ("AMKR", "0001047127", "封装测试"),
        ("NVDA", "0001045810", "下游需求"),
    ]:
        for kind, parser, url in [
            ("filings", "sec", f"https://data.sec.gov/submissions/CIK{cik}.json"),
            ("facts", "facts", f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"),
        ]:
            result.append(
                dict(
                    id=f"sec-{ticker.lower()}-{kind}",
                    name=f"SEC · {ticker} · {kind}",
                    url=url,
                    parser=parser,
                    official=True,
                    company=ticker,
                    stage=stage,
                )
            )
    return result


PARSERS = {
    "cfm": parse_cfm,
    "dram": parse_dram,
    "feed": parse_feed,
    "sec": parse_sec,
    "facts": parse_facts,
    "kioxia": parse_kioxia,
}


def collect(source):
    with httpx.Client(
        timeout=httpx.Timeout(28, connect=8),
        follow_redirects=True,
        headers={
            "User-Agent": "BreadTerminal/1.0 public industry research (local desktop)",
            "Accept": "text/html,application/json,application/rss+xml,application/xml;q=0.9,*/*;q=0.5",
        },
    ) as client:
        response = client.get(source["url"])
        response.raise_for_status()
        if len(response.content) > 15_000_000:
            raise ValueError("源响应过大")
        result = PARSERS[source["parser"]](response.text, source)
        if source["id"] == "cfm-nand":
            for event in result.get("events", [])[:4]:
                try:
                    detail = client.get(event["url"])
                    detail.raise_for_status()
                    doc = BeautifulSoup(detail.text, "html.parser")
                    article = doc.select_one(".article-box")
                    published = doc.select_one(".add-time")
                    if published and re.fullmatch(
                        r"20\d{2}-\d{2}-\d{2} \d{2}:\d{2}", published.get_text(strip=True)
                    ):
                        event["published_at"] = (
                            published.get_text(strip=True).replace(" ", "T") + ":00+08:00"
                        )
                    if article:
                        paragraphs = [p.get_text(" ", strip=True) for p in article.select("p")]
                        event["body"] = " ".join(paragraphs)[:1600]
                except Exception:
                    pass  # quote success remains valid; undated link stays explicitly undated
        if source.get("official") and source["parser"] == "feed":
            # Fetch at most two earnings releases, not a site crawl. Feed snippets may
            # omit the actual outlook; extract only text the company really published.
            releases = [e for e in result.get("events", []) if e["category"] == "业绩发布"][:2]
            for event in releases:
                try:
                    u = event["url"]
                    if urlparse(u).hostname not in (
                        "news.skhynix.com",
                        "news.samsung.com",
                        "nvidianews.nvidia.com",
                    ):
                        continue
                    detail = client.get(u)
                    detail.raise_for_status()
                    doc = BeautifulSoup(detail.text, "html.parser")
                    article = doc.select_one(
                        ".article-body, .entry-content, .article-content, .content-body, .post-content, .nv-press-article"
                    ) or doc.select_one("article.post")
                    if not article:
                        continue
                    paragraphs = [p.get_text(" ", strip=True) for p in article.select("p,li")]
                    event["body"] = " ".join(paragraphs)[:1600]
                    forward = [
                        p
                        for p in paragraphs
                        if GUIDANCE.search(p)
                        and len(p) > 45
                        and not re.search(
                            r"forward.looking statements|safe harbor|risks and uncertainties",
                            p,
                            re.I,
                        )
                    ]
                    if forward:
                        result["events"].append(
                            item(
                                source,
                                event["title"],
                                u,
                                event["published_at"],
                                "管理层指引",
                                " ".join(forward)[:1600],
                                basis="官方原文摘录（前瞻，不是实际业绩）",
                            )
                        )
                except Exception:
                    pass  # don't invent absent guidance when full release fails
        return result


def _price_is_stale(price: dict) -> bool:
    try:
        quoted = datetime.fromisoformat(price["quoted_at"])
        age = (datetime.now(timezone.utc) - quoted).total_seconds() / 86400
        limits = {"daily": 3, "weekly": 10, "monthly": 40}
        return age > limits.get(price.get("cadence", "daily"), 3)
    except (ValueError, TypeError, KeyError):
        return True


def _compute_aggregate(state: dict) -> dict:
    prices = []
    events = []
    statuses = []
    for source in state["sources"].values():
        prices.extend(source.get("data", {}).get("prices", []))
        events.extend(source.get("data", {}).get("events", []))
        statuses.append({k: v for k, v in source.items() if k != "data"})
    unique = {}

    def event_rank(event):
        official = event["evidence"].startswith(("官方", "SEC"))
        published = bool(event.get("published_at"))
        body_len = len(event.get("body", ""))
        return (official, published, body_len)

    for event in sorted(events, key=event_rank, reverse=True):
        title = re.sub(r"\s+[-–—]\s+[^-–—]{1,35}$", "", event["title"])
        identity = (
            re.sub(r"[\W_]+", "", title.lower()),
            event["category"],
            event.get("metric"),
            event.get("report_period"),
            event.get("value"),
        )
        if identity not in unique:
            unique[identity] = event
    events = sorted(
        unique.values(),
        key=lambda event: event.get("published_at") or "",
        reverse=True,
    )
    configured = {source["id"]: source for source in sources()}
    for ident, source in configured.items():
        if ident not in state["sources"]:
            statuses.append(
                {
                    **{k: v for k, v in source.items() if k != "parser"},
                    "status": "等待首次更新",
                    "last_success": None,
                }
            )
    return {
        "meta": {k: v for k, v in state.items() if k not in ("sources", "history")},
        "prices": [dict(price) for price in prices],
        "events": [dict(event) for event in events],
        "sources": [dict(status) for status in statuses],
        "history_count": len(state["history"]),
        "universe": [dict(stage=s, ticker=t, name=n) for s, t, n in UNIVERSE],
        "coverage": {
            "prices": len(prices),
            "events": len(events),
            "sources": len(statuses),
            "successful_sources": sum(bool(s.get("last_success")) for s in statuses),
        },
        "limitations": [
            "公开源聚合，不是全市场法定公告全集；A股/台股/韩股/日股交易所公告尚未完整接入。公司观察名单不代表已接入其官方公告。",
            "已接入CFM公开UFS部分合约报价及服务器DRAM月度合约趋势参考；DRAM/NAND完整连续合约价单未获授权；机构合约新闻只是观点摘要。HBM没有可核验的每日连续公开现货价单，仅跟踪供需、认证和合同原文。",
            "来源独立失败，保留成功缓存。源报价时间与采集时间分开；日频超过3天、周频超过10天、月频超过40天标旧报价，未注明日期不冒充实时。",
            "指引仅展示官方原文中明确前瞻段落；没有就留空。XBRL是GAAP实际业绩，累计期不等于单季，货币/单位保持原值。",
            "新闻线索可能含分析、传闻或转载，须点原文核验；无LLM、无付费数据、无模型假设自动写入。仅供本地研究，数据版权归原来源，批量再分发须另行获许可。",
        ],
    }


def _remember_state(state: dict) -> None:
    global _state, _aggregate
    _state = state
    _aggregate = _compute_aggregate(state)


def _refresh_aggregate() -> None:
    global _aggregate
    if _state is not None:
        _aggregate = _compute_aggregate(_state)


def initial():
    return {
        "schema": 1,
        "last_attempt": None,
        "last_success": None,
        "completed_at": None,
        "sources": {},
        "history": [],
        "last_error": None,
    }


def load():
    global _state
    if _state is None:
        try:
            loaded = json.loads(CACHE_PATH.read_text())
            if loaded.get("schema") != 1:
                loaded = initial()
        except (OSError, ValueError):
            loaded = initial()
        _remember_state(loaded)
    return _state


def persist(state):
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = CACHE_PATH.with_suffix(".tmp")
    with temporary.open("w") as stream:
        json.dump(state, stream, ensure_ascii=False, allow_nan=False)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, CACHE_PATH)


def merge_source(old, source, result=None, error=None, attempted=None):
    row = copy.deepcopy(old or {})
    row.update({k: v for k, v in source.items() if k != "parser"})
    row["last_attempt"] = attempted or now()
    if error:
        row.update(
            status="失败，使用历史缓存" if row.get("last_success") else "失败，暂无数据",
            error=str(error)[:240],
        )
    else:
        # collected_at changes aren't evidence of a new quote/document.
        def signatures(data):
            return [
                (
                    kind,
                    x.get("id"),
                    x.get("quoted_at"),
                    x.get("published_at"),
                    x.get("price"),
                    x.get("value"),
                    x.get("title"),
                )
                for kind, values in data.items()
                for x in values
            ]

        same = all(x in signatures(row.get("data", {})) for x in signatures(result or {}))
        merged = copy.deepcopy(result or {})
        if row.get("data", {}).get("events"):
            archived = {e["id"]: e for e in row["data"]["events"] if e["category"] != "管理层指引"}
            archived.update({e["id"]: e for e in merged.get("events", [])})
            merged["events"] = sorted(
                archived.values(), key=lambda e: e.get("published_at") or "", reverse=True
            )[:400]
        row.update(
            status="无变化" if same else "已更新", error=None, last_success=now(), data=merged
        )
    return row


def stop():
    _stop.set()


def refresh_worker():
    global _state, _running
    try:
        if _stop.is_set():
            return
        with LOCK:
            state = copy.deepcopy(load())
        successful = 0
        if _stop.is_set():
            return
        with ThreadPoolExecutor(max_workers=5, thread_name_prefix="memory-source") as pool:
            futures = {pool.submit(collect, source): source for source in sources()}
            for future in as_completed(futures):
                source = futures[future]
                ident = source["id"]
                try:
                    result = future.result()
                    row = merge_source(
                        state["sources"].get(ident), source, result, attempted=state["last_attempt"]
                    )
                    successful += 1
                except Exception as exc:
                    log.info("Memory source %s failed: %s", ident, exc)
                    row = merge_source(
                        state["sources"].get(ident),
                        source,
                        error=exc,
                        attempted=state["last_attempt"],
                    )
                state["sources"][ident] = row
                with LOCK:
                    _remember_state(copy.deepcopy(state))
        retried = {
            src["id"]
            for src in sources()
            if state["sources"].get(src["id"], {}).get("status", "").startswith("失败")
        }
        if retried and not _stop.is_set():
            with ThreadPoolExecutor(max_workers=3, thread_name_prefix="memory-retry") as pool:
                futures = {
                    pool.submit(collect, source): source
                    for source in sources()
                    if source["id"] in retried
                }
                for future in as_completed(futures):
                    source = futures[future]
                    ident = source["id"]
                    try:
                        result = future.result()
                        row = merge_source(
                            state["sources"].get(ident),
                            source,
                            result,
                            attempted=state["last_attempt"],
                        )
                        successful += 1
                    except Exception as exc:
                        log.info("Memory source retry %s failed: %s", ident, exc)
                        row = merge_source(
                            state["sources"].get(ident),
                            source,
                            error=exc,
                            attempted=state["last_attempt"],
                        )
                    state["sources"][ident] = row
                    with LOCK:
                        _remember_state(copy.deepcopy(state))
        if successful:
            state["last_success"] = now()
        state["completed_at"] = now()
        state["last_error"] = None if successful else "本轮所有来源失败，保留上次成功数据"
        # Quote history is keyed by exact specification + source time. No false daily updates.
        existing = {key(p["id"], p.get("quoted_at"), p.get("price")) for p in state["history"]}
        for source in state["sources"].values():
            for p in source.get("data", {}).get("prices", []):
                k = key(p["id"], p.get("quoted_at"), p.get("price"))
                if p.get("quoted_at") and k not in existing:
                    state["history"].append(p)
                    existing.add(k)
        state["history"] = state["history"][-6000:]
        persist(state)
        with LOCK:
            _remember_state(state)
    except Exception as exc:
        log.exception("Memory refresh failed")
        with LOCK:
            load()["last_error"] = str(exc)[:240]
            _refresh_aggregate()
    finally:
        with LOCK:
            _running = False


def request_refresh(reason="manual"):
    global _running
    _stop.clear()
    with LOCK:
        state = load()
        if _running:
            return {"accepted": False, "reason": "更新已在运行，合并本次请求"}
        if state.get("last_attempt"):
            elapsed = time.time() - datetime.fromisoformat(state["last_attempt"]).timestamp()
            if elapsed < MIN_INTERVAL:
                return {"accepted": False, "reason": f"{MIN_INTERVAL}秒防抖窗口内，保留最近更新"}
        state["last_attempt"] = now()
        state["reason"] = reason
        state["last_error"] = None
        _refresh_aggregate()
        _running = True
        threading.Thread(target=refresh_worker, name="storage-refresh", daemon=True).start()
    return {"accepted": True, "reason": "后台更新已启动"}


def snapshot():
    with LOCK:
        load()
        if _aggregate is None:
            _remember_state(_state or initial())
        running = _running
        aggregate = _aggregate
    prices = []
    for raw in aggregate["prices"]:
        item = dict(raw)
        item["stale"] = _price_is_stale(raw)
        prices.append(item)
    return {
        **aggregate["meta"],
        "updating": running,
        "prices": prices,
        "events": [dict(event) for event in aggregate["events"]],
        "sources": [dict(status) for status in aggregate["sources"]],
        "history_count": aggregate["history_count"],
        "universe": [dict(item) for item in aggregate["universe"]],
        "coverage": dict(aggregate["coverage"]),
        "limitations": list(aggregate["limitations"]),
    }
