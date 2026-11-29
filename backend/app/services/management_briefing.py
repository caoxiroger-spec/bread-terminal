"""Verified official article discovery and source-grounded management briefings."""
import hashlib
import io
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from html import escape
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup

from app.config import settings
from app.services import cache, guidance_service
from app.services.reported_facts import extract_reported_facts

NEWSROOMS = {
    "NVDA": "https://nvidianews.nvidia.com/helper-search-news?ct=releases&page=1&q=financial+results",
    "GOOG": "https://abc.xyz/investor/",
    "ARM": "https://investors.arm.com/financials/quarterly-annual-results",
    "MRVL": "https://investor.marvell.com/financial-information/financial-results",
    "PDD": "https://investor.pddholdings.com/news-releases",
    "GLW": "https://investor.corning.com/investor-relations/financials/quarterly-results/default.aspx",
    "AAPL": "https://www.apple.com/newsroom/archive/",
}
RELEVANT = re.compile(r"financial.results|quarterly.results|quarter(?:\s+20\d{2})?.results|quarter.eps|results.for.the.(?:first|second|third|fourth).quarter|Q[1-4]\s+20\d{2}\s+Update|earnings|outlook|guidance|interview|transcript|conference.call|cfo.commentary|prepared.remarks|shareholder.letter|财报|访谈|业绩|指引", re.I)


def fetch_public(url, hosts):
    for _ in range(4):
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.hostname not in hosts or parts.username or parts.port not in (None, 443):
            raise ValueError("来源跳转至未核验域名")
        user_agent = settings.sec_user_agent if parts.hostname == "www.sec.gov" else "Bread-terminal/1.0"
        with httpx.stream("GET", url, headers={"User-Agent": user_agent, "Accept": "text/html, application/pdf"}, timeout=httpx.Timeout(12, connect=4)) as response:
            if response.status_code in {301, 302, 303, 307, 308}:
                url = urljoin(url, response.headers.get("location", ""))
                continue
            response.raise_for_status()
            if not any(kind in response.headers.get("content-type", "") for kind in ("html", "pdf")):
                raise ValueError("该来源不是可读取的网页或 PDF 正文")
            chunks, size = [], 0
            for chunk in response.iter_bytes():
                size += len(chunk)
                if size > 8_000_000:
                    raise ValueError("原文超出读取大小上限")
                chunks.append(chunk)
            return url, b"".join(chunks)
    raise ValueError("来源重定向次数过多")


def summarize_html(raw, url, title_hint=None, filed=None):
    soup = BeautifulSoup(raw, "html.parser")
    def clean(node):
        return " ".join(node.get_text(" ", strip=True).split())
    title_node = next((node for node in soup.select("h1, h2, h3") if RELEVANT.search(clean(node)) and len(clean(node)) > 25), None) or soup.find("title")
    title = clean(title_node) if title_node else ""
    headline = next((node for node in soup.select("b,strong,span,p,div,font,td,center") if not node.find(["h1", "h2", "h3", "p", "div", "table"]) and 30 <= len(clean(node)) <= 180 and re.search(r"\b(?:announces|reports)\b.{0,130}(?:results|earnings|EPS)", clean(node), re.I)), None)
    if headline:
        title = clean(headline)
        if re.search(r"\b(?:FOR THE|FOR|OF|AND)$", title, re.I):
            continuation = headline.find_next_sibling(["div", "p"])
            if continuation and len(clean(continuation)) < 100 and re.search(r"quarter|fiscal|results", clean(continuation), re.I):
                title += " " + clean(continuation)
    deck = re.search(r"\bQ[1-4]\s+20\d{2}\s+Update\b", soup.get_text(" ", strip=True)[:300])
    if deck:
        title = f"{title_hint or ''} {deck[0]}".strip()
    conference = re.search(r"20\d{2}\s+(?:First|Second|Third|Fourth) Quarter Earnings Conference", clean(soup)[:350], re.I)
    if conference and title_hint:
        title = f"{title_hint} {conference[0]}"
    if not RELEVANT.search(title):
        title = next((clean(node) for node in soup.select("b,strong,p,div") if not node.find(["h1", "h2", "h3", "p", "div", "table"]) and 30 <= len(clean(node)) <= 220 and RELEVANT.search(clean(node))), "")
    if not title and title_hint and RELEVANT.search(soup.get_text(" ", strip=True)):
        title = title_hint
    if not title or not RELEVANT.search(title) or title.lower().strip() in {"financial results", "quarterly results", "earnings", "news releases"}:
        return None
    if re.match(r"^(?:quarterly results|financial results|news releases)\b", title, re.I) and not re.search(r"20\d{2}|FY\d{2}", title, re.I):
        return None
    body = soup.select_one("div.article, .news-details, .NewsDetail, .release-body, [itemprop=articleBody]") or soup.find("main") or soup.find("article") or soup
    for node in body.select("script,style,nav,footer,header,form"):
        node.decompose()
    text = clean(body)
    date_text = text.replace(title, "")
    date = None
    for node in soup.select('meta[property="article:published_time"], meta[name="date"], time[datetime]'):
        value = node.get("content") or node.get("datetime")
        try:
            date = datetime.fromisoformat(value.replace("Z", "+00:00")).date().isoformat()
            break
        except (ValueError, TypeError):
            pass
    if not date:
        match = re.search(r"\b(\d{1,2})[ -]([A-Za-z]{3})[ -](20\d{2})\b", date_text)
        if match:
            try:
                date = datetime.strptime(" ".join(match.groups()), "%d %b %Y").date().isoformat()
            except ValueError:
                pass
    if not date:
        match = re.search(r"\b(January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+20\d{2}\b", date_text, re.I)
        if match:
            try:
                date = datetime.strptime(match[0].replace(",", ""), "%B %d %Y").date().isoformat()
            except ValueError:
                pass
    date_basis = "SEC 提交日期" if filed else "原文发布日期"
    if filed:
        date = filed
    if not date:
        return None
    if date > datetime.now(timezone.utc).date().isoformat():
        return None
    points = []
    reported = re.search(r"(?:reported\s+(?:record\s+)?revenue|(?:^|[.!?]\s+)(?:Total\s+)?revenue\s+reached)[^.]{0,130}?\$([\d,.]+)\s*(billion|million)", text, re.I)
    if reported:
        points.append(f"已披露收入：{reported[1]} {'十亿' if reported[2].lower() == 'billion' else '百万'}美元。")
    revenue_was = re.search(r"(?:^|[•.;]\s*)Revenue was \$([\d,.]+) (billion|million) and increased ([\d.]+)%", text, re.I)
    if revenue_was:
        points.append(f"披露收入：{revenue_was[1]} {'十亿' if revenue_was[2].lower() == 'billion' else '百万'}美元，同比增长 {revenue_was[3]}%。")
    revenue_comparison = re.search(r"Revenue of \$([\d,.]+)\s*(billion|million) versus \$([\d,.]+)\s*(billion|million) for the prior quarter", text, re.I)
    if revenue_comparison:
        points.append(f"本季收入：{revenue_comparison[1]} {'十亿' if revenue_comparison[2].lower() == 'billion' else '百万'}美元；上季收入：{revenue_comparison[3]} {'十亿' if revenue_comparison[4].lower() == 'billion' else '百万'}美元。")
    for pattern, label in ((r"(?<!non-)(?<!Non-)\bGAAP net income of \$([\d,.]+)\s*(billion|million)", "GAAP 净利润"), (r"Non-GAAP net income of \$([\d,.]+)\s*(billion|million)", "非 GAAP 净利润"), (r"Operating cash flow of \$([\d,.]+)\s*(B|billion|million)\b", "经营活动现金流")):
        amount = re.search(pattern, text, re.I)
        if amount:
            points.append(f"{label}：{amount[1]} {'百万' if amount[2].lower() == 'million' else '十亿'}美元。")
    if deck:
        fcf = re.search(r"Free cash flow\d* of (negative )?\$([\d.]+)B", text, re.I)
        if fcf:
            points.append(f"自由现金流：{'负 ' if fcf[1] else ''}{fcf[2]} 十亿美元。")
        operating = re.search(r"\$([\d.]+)B GAAP operating income", text, re.I)
        if operating:
            points.append(f"GAAP 经营利润：{operating[1]} 十亿美元。")
    posted = re.search(r"posted (?:record )?quarterly revenue of \$([\d,.]+)\s*(billion|million)(?:,?\s+up\s+([\d.]+)\s*percent)?", text, re.I)
    if posted:
        points.append(f"当季披露收入：{posted[1]} {'十亿' if posted[2].lower() == 'billion' else '百万'}美元" + (f"，同比增长 {posted[3]}%" if posted[3] else "") + "。")
    for metric, label in (("Consolidated Alphabet revenues", "Alphabet 合并收入"), ("Google Cloud.*?revenues", "Google Cloud 收入"), ("core sales", "核心销售额（非 GAAP）")):
        growth = re.search(metric + r"\s+(?:increased|grew)\s+([\d.]+)%[^;。]{0,65}?\bto\s+\$([\d,.]+)\s*(billion|million)", text, re.I)
        if growth:
            points.append(f"{label}增长 {growth[1]}%，达到 {growth[2]} {'十亿' if growth[3].lower() == 'billion' else '百万'}美元。")
    core_outlook = re.search(r"management expects core sales to grow[^.]{0,100}?range of \$([\d.]+) billion to \$([\d.]+) billion", text, re.I)
    if core_outlook:
        points.append(f"管理层核心销售额预期：{core_outlook[1]} 至 {core_outlook[2]} 十亿美元，属非 GAAP 前瞻口径。")
    dollar_revenue = re.search(r"In US dollars, (?:first|second|third|fourth) quarter revenue was \$([\d,.]+) billion", text, re.I)
    if dollar_revenue:
        points.append(f"本季美元口径收入：{dollar_revenue[1]} 十亿美元；与新台币报表金额分开列示。")
    revenue_range = re.search(r"Revenue (?:is expected )?to be between US\$([\d.]+) billion and US\$([\d.]+) billion", text, re.I)
    if revenue_range:
        points.append(f"下一季度收入预期：{revenue_range[1]} 至 {revenue_range[2]} 十亿美元。")
    for metric, label in (("Gross profit margin", "毛利率"), ("Operating profit margin", "经营利润率")):
        range_match = re.search(metric + r" (?:is expected )?to be between ([\d.]+)% and ([\d.]+)%", text, re.I)
        if range_match:
            points.append(f"{label}预期：{range_match[1]}% 至 {range_match[2]}%。")
    if "Berkshire" in text and re.search(r"Dollar amounts are in millions", text, re.I) and re.search(r"(?:First|Second|Third|Fourth) Quarter\s+(?:First (?:Six|Nine) Months|20\d{2})", text):
        for metric, label in (("Net earnings attributable to Berkshire shareholders", "当季归属股东净利润"), ("Operating earnings", "当季经营利润（剔除投资损益等项目）")):
            number = re.search(metric + r"\s*\.*\s*\$?\s*([\d,]+)", text)
            if number:
                points.append(f"{label}：{number[1]} 百万美元。")
    rmb_revenue = re.search(r"Total revenues (?:in the quarter )?were RMB\s*([\d,.]+)\s*(billion|million)", text, re.I)
    if rmb_revenue:
        points.append(f"披露营业收入：{rmb_revenue[1]} {'十亿' if rmb_revenue[2].lower() == 'billion' else '百万'}人民币，未混用美元折算值。")
    rmb_profit = re.search(r"Net income attributable to ordinary shareholders (?:in the quarter )?was RMB\s*([\d,.]+)\s*(billion|million)", text, re.I)
    if rmb_profit:
        points.append(f"归属普通股股东净利润：{rmb_profit[1]} {'十亿' if rmb_profit[2].lower() == 'billion' else '百万'}人民币。")
    outlook_start = re.search(r"Turning now to guidance|Business Outlook|Financial Outlook|NVIDIA.s outlook", text, re.I) or re.search(r"\bOutlook\b|\bGuidance\b", text, re.I)
    outlook = text[outlook_start.start():outlook_start.start() + 4000] if outlook_start else ""
    table_guide = re.search(r"Revenue\s+\$([\d.]+)\s*billion\s*±\s*\$([\d.]+)\s*billion", outlook)
    if table_guide:
        points.append(f"收入指引表：{table_guide[1]} 十亿美元，上下浮动 {table_guide[2]} 十亿美元；属于前瞻预期。")
    guide = re.search(r"(?:Revenue\s+(?:is\s+)?expected\s+to\s+be|we expect revenue of)\s+\$([\d,.]+)\s*(billion|million)(?:,?\s+plus or minus\s+([\d.]+)%)?", outlook, re.I)
    if guide:
        tolerance = re.match(r"\s+plus or minus\s+\$([\d,.]+)\s*(million|billion)", outlook[guide.end():], re.I)
        range_text = f"，上下浮动 {guide[3]}%" if guide[3] else f"，上下浮动 {tolerance[1]} {'百万' if tolerance[2].lower() == 'million' else '十亿'}美元" if tolerance else ""
        points.append(f"管理层收入预期：{guide[1]} {'十亿' if guide[2].lower() == 'billion' else '百万'}美元" + range_text + "；属于前瞻指引，并非已实现收入。")
    margin = re.search(r"GAAP and non-GAAP gross margins are expected to be\s+([\d.]+)%\s+and\s+([\d.]+)%", outlook, re.I)
    if margin:
        points.append(f"毛利率预期：GAAP {margin[1]}%，非 GAAP {margin[2]}%，两种口径分开比较。")
    for metric, label in (("Royalty revenue", "版税收入"), ("licensing revenue", "授权收入")):
        growth = re.search(metric + r" grew\s+(\d+(?:\.\d+)?)%[^.]{0,40}?\$([\d,.]+)\s*(million|billion)", text, re.I)
        if growth:
            points.append(f"{label}增长 {growth[1]}%，达到 {growth[2]} {'百万' if growth[3].lower() == 'million' else '十亿'}美元。")
    operating_margin = re.search(r"non-GAAP operating margin of (?:about )?([\d.]+)%", text, re.I)
    if operating_margin:
        points.append(f"披露非 GAAP 经营利润率：{operating_margin[1]}%，与 GAAP 口径不同。")
    topics = {"Blackwell": "Blackwell", "Vera Rubin": "Vera Rubin", "China": "中国市场", "capital expenditure": "资本开支", "buyback": "股份回购", "AI": "人工智能", "royalty": "版税收入", "licensing": "授权收入", "data center": "数据中心", "tariff": "关税", "supply chain": "供应链", "Cloud": "云业务", "Temu": "Temu", "gross margin": "毛利率"}
    products = [label for name, label in topics.items() if re.search(r"\b" + name + r"\b", text, re.I)]
    if products:
        points.append("原文涉及：" + "、".join(products) + "。")
    quote_match = re.search(r'[“"]([^”"]{40,1500})[”"]\s*,?\s*(?:said|says)', text)
    fallback = re.search(r"(?:Revenue reached|Total revenue grew|Company reported|We expect revenue)[^.]+(?:\.[0-9][^.]+)?", text, re.I)
    excerpt = " ".join((quote_match[1] if quote_match else fallback[0] if fallback else text).split()[:24])
    notice = bool(re.search(r"sets conference|to host|will host|schedules|to report|information regarding", title, re.I))
    kind = "event_notice" if notice else "interview" if re.search(r"interview|transcript|conference call|cfo commentary", title, re.I) else "guidance"
    if notice:
        points = ["这是电话会日程公告，不是会议实录或管理层访谈摘要。"]
    return {"id": hashlib.sha256(url.encode()).hexdigest()[:20], "title": title, "url": url, "date": date, "date_basis": date_basis,
            "source": urlsplit(url).hostname, "kind": kind, "key_points": points,
            "excerpt": excerpt, "summary_basis": "原文数据抽取与议题归类；未使用生成式摘要", "verified": True,
            "checked_at": datetime.now(timezone.utc).isoformat(), "content_available": True,
            "disclosed_facts": extract_reported_facts(text, url, date)}


def summarize_document(raw, url, label):
    if not raw.lstrip().startswith(b"%PDF"):
        return summarize_html(raw, url)
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(raw))
    if reader.is_encrypted or len(reader.pages) > 100:
        raise ValueError("不读取加密或超长 PDF")
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    if len(text) > 800000:
        raise ValueError("PDF 文本过长")
    html = f"<article><h1>{escape(label)}</h1><p>{escape(text)}</p></article>"
    result = summarize_html(html, url)
    if result:
        result["summary_basis"] = "官方 PDF 正文数据抽取与议题归类；未使用生成式摘要"
    return result


def discover_links(raw, final, hosts, ticker):
    soup = BeautifulSoup(raw, "html.parser")
    result = []
    for link in soup.select("a[href]"):
        url = urljoin(final, link["href"])
        label = link.get_text(" ", strip=True)
        context = link.find_parent(["dt", "tr", "li"])
        if context and len(context.get_text(" ", strip=True)) < 300:
            label = context.get_text(" ", strip=True)
        if urlsplit(url).hostname in hosts and RELEVANT.search(label + " " + url) and url != final:
            result.append((url, hosts, f"{ticker} {label}"))
    result.sort(key=lambda item: 0 if re.search(r"transcript|commentary|prepared.remarks", item[2], re.I) else 1)
    return list({row[0]: row for row in result}.values())[:8]


def sec_briefings(ticker):
    from app.services.filing_facts import resolve_cik
    cik = resolve_cik(ticker)
    if not cik or not settings.sec_enabled:
        return [], []
    source = f"https://data.sec.gov/submissions/CIK{cik}.json"
    try:
        response = httpx.get(source, headers={"User-Agent": settings.sec_user_agent}, timeout=12)
        response.raise_for_status()
        body = response.json()
        if int(body.get("cik", -1)) != int(cik):
            raise ValueError("SEC 返回公司身份不一致")
        recent = body.get("filings", {}).get("recent", {})
        entries = []
        for i, form in enumerate(recent.get("form", [])):
            if form not in {"8-K", "6-K"}:
                continue
            if form == "8-K" and "2.02" not in recent.get("items", [""] * len(recent["form"]))[i]:
                continue
            document = recent["primaryDocument"][i]
            if form == "6-K" and re.search(r"monthend|dividend|board|changeof|revenue20", document, re.I):
                continue
            accession = recent["accessionNumber"][i]
            date = recent["filingDate"][i]
            if (datetime.now(timezone.utc).date() - datetime.fromisoformat(date).date()).days > 180:
                continue
            base = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}/"
            entries.append((urljoin(base, document), date, base))
            if len(entries) == (6 if form == "6-K" else 2):
                break
        articles, failures = [], []
        # Serial requests keep this fallback within SEC's published request limits.
        for url, filed, base in entries:
            try:
                final, raw = fetch_public(url, {"www.sec.gov"})
                soup = BeautifulSoup(raw, "html.parser")
                links = list(dict.fromkeys(urljoin(final, a["href"]) for a in soup.select("a[href]") if re.search(r"ex(?:hibit)?[ _-]?99|\b99\.1\b|earnings|results|guidance|press.release", a["href"] + " " + a.get_text(" ", strip=True), re.I)))
                for target in [link for link in links if link.startswith(base)][:2]:
                    document_url, content = fetch_public(target, {"www.sec.gov"})
                    result = summarize_html(content, document_url, title_hint=ticker, filed=filed)
                    if result:
                        result["source"] = "SEC EDGAR / 公司官方业绩公告"
                        articles.append(result)
            except Exception as exc:
                failures.append({"url": url, "error": str(exc)[:160]})
            if articles:
                break
        return articles, failures
    except Exception as exc:
        return [], [{"url": source, "error": str(exc)[:160]}]


def get_briefing(ticker, refresh=False):
    key = f"management-briefing:v8:{ticker}"
    if refresh:
        cache.delete(key)
    def load():
        resources = guidance_service._IR_RESOURCES.get(ticker, {})
        primary = NEWSROOMS.get(ticker)
        if ticker == "BRK.B":
            primary = f"https://www.berkshirehathaway.com/news/{datetime.now(timezone.utc).year}news.html"
        roots = list(dict.fromkeys(filter(None, [primary, resources.get("results"), resources.get("events")])))[:3]
        articles, failures, candidates = [], [], []
        def discover(root):
            hosts = {urlsplit(root).hostname}
            final, content = fetch_public(root, hosts)
            return discover_links(content, final, hosts, ticker)
        with ThreadPoolExecutor(max_workers=3) as executor:
            futures = [(root, executor.submit(discover, root)) for root in roots]
            for root, future in futures:
                try:
                    candidates.extend(future.result())
                except Exception as exc:
                    failures.append({"url": root, "error": str(exc)[:160]})
        candidates = list({row[0]: row for row in candidates}.values())[:10]
        def article(candidate):
            url, hosts, label = candidate
            try:
                final, raw = fetch_public(url, hosts)
                result = summarize_document(raw, final, label)
                if result:
                    return result
            except Exception:
                pass
            return None
        with ThreadPoolExecutor(max_workers=4) as executor:
            articles = [row for row in executor.map(article, candidates) if row]
        def substantive(row):
            return row["kind"] != "event_notice" and any(
                not point.startswith("原文涉及：") for point in row["key_points"]
            )
        if not any(substantive(row) for row in articles):
            sec_articles, sec_failures = sec_briefings(ticker)
            if any(substantive(row) for row in sec_articles):
                articles = [row for row in articles if substantive(row) or row["kind"] == "event_notice"]
            articles.extend(sec_articles)
            failures.extend(sec_failures)
        unique = {}
        for row in articles:
            identity = (row["title"].casefold(), row["date"], row["kind"])
            if identity not in unique or len(row["key_points"]) > len(unique[identity]["key_points"]):
                unique[identity] = row
        articles = list(unique.values())
        articles.sort(key=lambda row: row["date"], reverse=True)
        return {"ticker": ticker, "articles": articles, "failures": failures, "data_available": bool(articles),
                "retrieved_at": datetime.now(timezone.utc).isoformat()}
    return cache.get_or_set(key, 900, load)
