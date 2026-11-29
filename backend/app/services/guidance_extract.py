"""Deterministic extraction of official management guidance from press-release text."""
from __future__ import annotations

import re
from datetime import date, datetime

# Official press-release language only. Call transcripts are out of scope for v1.
# Amounts like $108.0 billion, plus or minus 2%.
_MONEY = r"\$?\s*([0-9][0-9,]*(?:\.\d+)?)\s*(trillion|billion|million|thousand|tn|bn|mm|m|k)?"
_PCT = r"([0-9]+(?:\.\d+)?)\s*%"
_BP = r"([0-9]+(?:\.\d+)?)\s*(?:basis points|bps|bp)\b"

REVENUE = re.compile(
    r"(?:(?:net\s+)?(?:revenue|sales)|营收|收入)\s+(?:is\s+|are\s+)?(?:expected|expects|estimated|guided)\s+"
    r"(?:to\s+be|at|of|to)\s+(?:approximately\s+)?(?P<mid>" + _MONEY + r")"
    r"(?:\s*,?\s*plus or minus\s+(?P<band>" + _PCT + r"))?",
    re.I,
)
REVENUE_RANGE = re.compile(
    r"(?:(?:net\s+)?(?:revenue|sales)|营收|收入)(?:(?!\.(?:\s|$)).){0,80}?(?:expected|expects|estimated|guided)"
    r"(?:(?!\.(?:\s|$)).){0,40}?(?:between|from|of|to be)?\s*(?P<low>" + _MONEY + r")\s*(?:to|and|–|-)\s*(?P<high>" + _MONEY + r")",
    re.I,
)
GROSS_MARGIN = re.compile(
    r"(?P<head>(?:GAAP and non-GAAP |non-GAAP |GAAP )?gross margins?)\s+"
    r"(?:is\s+|are\s+)?(?:expected|expects|estimated|guided)\s+(?:to\s+be|at|of)\s+"
    r"(?P<body>(?:(?!\.(?:\s|$)).){0,180})",
    re.I,
)
TAX_RATE = re.compile(
    r"(?:expect(?:s|ed)?|estimated|guided).{0,100}?(?P<head>(?:full[- ]year\s+)?(?:GAAP and non-GAAP |non-GAAP |GAAP )?(?:effective\s+)?tax rates?)"
    r"\s+(?:is\s+|are\s+)?(?:expected|expects|estimated|guided\s+)?(?:to\s+be|at|of)\s+"
    r"(?P<body>(?:(?!\.(?:\s|$)).){0,180})",
    re.I,
)
OPEX = re.compile(
    r"(?P<head>(?:GAAP and non-GAAP |non-GAAP |GAAP )?operating expenses?)\s+"
    r"(?:is\s+|are\s+)?(?:expected|expects|estimated|guided)\s+(?:to\s+be|at|of)\s+"
    r"(?:approximately\s+)?(?P<body>(?:(?!\.(?:\s|$)).){0,200})",
    re.I,
)
EPS = re.compile(
    r"(?P<head>(?:diluted\s+|basic\s+)?(?:(?:non-GAAP|GAAP)\s+)?(?:EPS|earnings per share))\s+"
    r"(?:is\s+|are\s+)?(?:expected|expects|estimated|guided)\s+(?:to\s+be|at|of)\s+"
    r"(?P<body>(?:(?!\.(?:\s|$)).){0,160})",
    re.I,
)
SCALE = {
    "trillion": 1e12, "tn": 1e12,
    "billion": 1e9, "bn": 1e9,
    "million": 1e6, "mm": 1e6, "m": 1e6,
    "thousand": 1e3, "k": 1e3,
}
PERIOD = re.compile(
    r"(?P<quarter>first|second|third|fourth|1st|2nd|3rd|4th|q[1-4])"
    r"(?:\s+quarter)?(?:\s+of)?(?:\s+fiscal)?(?:\s+(?P<year>20\d{2}))?"
    r"|fiscal\s+(?P<fy>20\d{2})|(?P<full>full[- ]year|for the year)",
    re.I,
)
QUARTER_NUM = {
    "first": 1, "1st": 1, "q1": 1,
    "second": 2, "2nd": 2, "q2": 2,
    "third": 3, "3rd": 3, "q3": 3,
    "fourth": 4, "4th": 4, "q4": 4,
}


def _number(text: str | None, unit: str | None = None) -> float | None:
    if text is None:
        return None
    try:
        value = float(text.replace(",", ""))
    except (TypeError, ValueError):
        return None
    if unit:
        value *= SCALE.get(unit.lower(), 1)
    return value


def _money(match, prefix=""):
    mid = _number(match.group(prefix + "1") if prefix else match.group(1),
                  match.group(prefix + "2") if prefix else match.group(2))
    return mid


def _percent_or_band(body: str) -> dict:
    """Parse mid / low / high from '74.0%, plus or minus 50 basis points' or '16.5%, plus or minus 1%'."""
    body = body.replace("respectively", " ")
    percents = [float(value) / 100.0 for value in re.findall(r"([0-9]+(?:\.\d+)?)\s*%", body)]
    band_pct = re.search(r"plus or minus\s+" + _PCT, body, re.I)
    band_bp = re.search(r"plus or minus\s+" + _BP, body, re.I)
    if not percents:
        return {}
    # "GAAP and non-GAAP ... 74.8% and 75.0%, respectively" — use the first (GAAP) mid.
    mid = percents[0]
    low = high = mid
    if band_bp:
        width = float(band_bp.group(1)) / 10000.0
        low, high = mid - width, mid + width
    elif band_pct:
        width = float(band_pct.group(1)) / 100.0
        low, high = mid - width, mid + width
    elif len(percents) >= 2 and "to" in body.lower():
        low, high = min(percents[0], percents[1]), max(percents[0], percents[1])
        mid = (low + high) / 2
    return {"low": low, "mid": mid, "high": high}


def _money_range(body: str) -> dict:
    amounts = list(re.finditer(_MONEY, body, re.I))
    if not amounts:
        return {}
    values = [_number(m.group(1), m.group(2)) for m in amounts]
    values = [value for value in values if value is not None]
    if not values:
        return {}
    if len(values) >= 2 and re.search(r"\b(and|to|respectively)\b", body, re.I):
        # GAAP and non-GAAP $9.2 billion and $9.0 billion — keep both, mid = GAAP (first)
        return {"low": min(values[0], values[1]), "mid": values[0], "high": max(values[0], values[1]),
                "gaap": values[0], "non_gaap": values[1] if len(values) > 1 else None}
    mid = values[0]
    band = re.search(r"plus or minus\s+" + _PCT, body, re.I)
    if band:
        width = float(band.group(1)) / 100.0
        return {"low": mid * (1 - width), "mid": mid, "high": mid * (1 + width)}
    return {"low": mid, "mid": mid, "high": mid}


def _period(text: str, default: str = "next_quarter") -> dict:
    window = text[:400] if text else ""
    matches = list(PERIOD.finditer(window))
    match = matches[-1] if matches else None
    if not match:
        return {"period": default, "period_label": None, "fiscal_year": None, "quarter": None}
    if match.group("full") or (match.group("fy") and not match.group("quarter")):
        year = int(match.group("fy")) if match.group("fy") else None
        return {"period": "fiscal_year", "period_label": f"FY{year}" if year else "full year",
                "fiscal_year": year, "quarter": None}
    raw = (match.group("quarter") or "").lower()
    quarter = QUARTER_NUM.get(raw)
    year = int(match.group("year") or match.group("fy") or 0) or None
    label = f"Q{quarter}" + (f" FY{year}" if year else "")
    return {"period": "next_quarter", "period_label": label, "fiscal_year": year, "quarter": quarter}


def _basis(head: str) -> str:
    head = (head or "").lower()
    if "gaap and non-gaap" in head or "non-gaap and gaap" in head:
        return "gaap_and_non_gaap"
    if "non-gaap" in head:
        return "non_gaap"
    if "gaap" in head:
        return "gaap"
    return "unspecified"


def _excerpt(text: str, start: int, end: int, limit: int = 300) -> str:
    piece = text[max(0, start - 40):min(len(text), end + 40)].strip()
    return re.sub(r"\s+", " ", piece)[:limit]


def extract(text: str, source_url: str = "", filed: str | None = None, extractor: str = "rules.v1") -> list[dict]:
    """Return structured guidance facts from one official document. Never invent numbers."""
    if not text:
        return []
    facts = []
    for match in REVENUE.finditer(text):
        mid = _number(match.group(2), match.group(3))
        if mid is None:
            continue
        plus = re.search(r"plus or minus\s+([0-9]+(?:\.\d+)?)\s*%", match.group(0), re.I)
        width = float(plus.group(1)) / 100.0 if plus else 0.0
        facts.append(_fact("revenue", text, match, mid * (1 - width), mid, mid * (1 + width),
                           "USD", _basis(match.group(0)), source_url, filed, extractor))
    if not any(fact["metric"] == "revenue" for fact in facts):
        for match in REVENUE_RANGE.finditer(text):
            # groups: low money (2 groups) then high money (2 groups) plus named
            nums = list(re.finditer(_MONEY, match.group(0), re.I))
            if len(nums) < 2:
                continue
            low = _number(nums[0].group(1), nums[0].group(2))
            high = _number(nums[1].group(1), nums[1].group(2))
            if low is None or high is None:
                continue
            facts.append(_fact("revenue", text, match, min(low, high), (low + high) / 2, max(low, high),
                               "USD", _basis(match.group(0)), source_url, filed, extractor))
            break
    for metric, pattern, kind in (
        ("gross_margin", GROSS_MARGIN, "rate"),
        ("tax_rate", TAX_RATE, "rate"),
        ("operating_expenses", OPEX, "money"),
        ("eps", EPS, "eps"),
    ):
        for match in pattern.finditer(text):
            body = match.group("body")
            parsed = _percent_or_band(body) if kind in {"rate", "eps"} else _money_range(body)
            if kind == "eps":
                # EPS often "$1.20 to $1.30" without percent; fall back to money tokens as dollars
                if not parsed or (parsed.get("mid") or 0) > 5 and "%" not in body:
                    dollars = [float(value) for value in re.findall(r"\$?\s*([0-9]+(?:\.\d+)?)", body)]
                    # Ignore trailing year-like numbers
                    dollars = [value for value in dollars if value < 1000]
                    if dollars:
                        low, high = min(dollars), max(dollars)
                        parsed = {"low": low, "mid": sum(dollars) / len(dollars), "high": high}
            if not parsed:
                continue
            facts.append(_fact(metric, text, match, parsed["low"], parsed["mid"], parsed["high"],
                               "USD" if kind != "rate" else None, _basis(match.group("head")),
                               source_url, filed, extractor))
    return facts


def _fact(metric, text, match, low, mid, high, currency, basis, url, filed, extractor):
    period = _period(text[max(0, match.start() - 280):match.end() + 80])
    return {
        "metric": metric,
        "period": period["period"],
        "period_label": period["period_label"],
        "fiscal_year": period["fiscal_year"],
        "quarter": period["quarter"],
        "low": low,
        "mid": mid,
        "high": high,
        "currency": currency,
        "basis": basis,
        "excerpt": _excerpt(text, match.start(), match.end()),
        "extractor": extractor,
        "source_url": url,
        "filed": filed,
    }


def official_documents(ticker: str, documents: list[dict] | None = None) -> list[dict]:
    """Load official 8-K / Ex.99.1 (or 6-K) texts. Call transcripts are excluded."""
    if documents is not None:
        return documents
    from app.services.management_briefing import sec_briefings
    articles, _failures = sec_briefings(ticker)
    out = []
    for article in articles:
        title = article.get("title") or article.get("label") or ""
        url = article.get("url") or article.get("source_url") or ""
        if re.search(r"transcript|prepared remarks|commentary|conference call", title + " " + url, re.I):
            continue
        text = article.get("text") or article.get("body") or article.get("summary") or ""
        if not text and article.get("paragraphs"):
            text = "\n".join(article["paragraphs"])
        out.append({
            "title": title,
            "url": url,
            "filed": article.get("filed") or article.get("date"),
            "text": text,
        })
    return out


def extract_ticker(ticker: str, documents: list[dict] | None = None) -> dict:
    docs = official_documents(ticker, documents)
    facts = []
    for doc in docs:
        facts.extend(extract(doc.get("text") or "", doc.get("url") or "", doc.get("filed"), "rules.v1"))
    return {
        "ticker": ticker,
        "facts": facts,
        "documents": [{"title": doc.get("title"), "url": doc.get("url"), "filed": doc.get("filed")} for doc in docs],
        "data_available": bool(facts),
        "extractor": "rules.v1",
    }



def number_appears_in_excerpt(value, excerpt: str) -> bool:
    """Accept the raw, percent, or scale-suffixed form of a number inside the quoted excerpt."""
    if value is None:
        return True
    value = float(value)
    nums = [float(token) for token in re.findall(r"[0-9]+(?:\.[0-9]+)?", excerpt)]
    scales = [1]
    if re.search(r"trillion|\btn\b", excerpt, re.I):
        scales.append(1e12)
    if re.search(r"billion|\bbn\b", excerpt, re.I):
        scales.append(1e9)
    if re.search(r"million|\bmm\b", excerpt, re.I):
        scales.append(1e6)
    if re.search(r"thousand|\bk\b", excerpt, re.I):
        scales.append(1e3)
    if "%" in excerpt:
        scales.append(0.01)
    if re.search(r"basis points|\bbps\b|\bbp\b", excerpt, re.I):
        scales.append(0.0001)
    for number in nums:
        for scale in scales:
            if abs(number * scale - value) <= max(1e-9, abs(value) * 1e-6):
                return True
    return False

def optional_llm_extract(text: str, enabled: bool, run) -> dict:
    """Optional LLM path. `run` is only called when enabled; output must quote the source."""
    if not enabled:
        return {"ai": {"available": False}, "facts": []}
    payload = run(text)
    facts = []
    for item in payload.get("facts", []):
        excerpt = (item.get("excerpt") or "").strip()
        if not excerpt or excerpt not in text:
            continue
        for key in ("low", "mid", "high"):
            value = item.get(key)
            if value is None:
                continue
            if not number_appears_in_excerpt(value, excerpt):
                item = None
                break
        if not item:
            continue
        allowed = {"metric", "period", "period_label", "fiscal_year", "quarter", "low", "mid", "high",
                   "currency", "basis", "excerpt", "extractor"}
        extra = set(item) - allowed
        if extra:
            continue
        item = {**item, "extractor": "llm.v1"}
        facts.append(item)
    return {"ai": {"available": True, "accepted": len(facts)}, "facts": facts}


def annual_reported_revenue(rows: list[dict], fy_end: str) -> float | None:
    """Pick the annual revenue fact whose period end matches the base / FY end date."""
    annual = [row for row in rows if row.get("period_type") in {"annual", "FY", "year"} and row.get("metric") in {"营业收入", "revenue", "Revenues", "Revenue"}]
    exact = [row for row in annual if (row.get("end") or "")[:10] == fy_end[:10]]
    pool = exact or annual
    if not pool:
        return None
    pool.sort(key=lambda row: row.get("end") or "", reverse=True)
    return _scaled(pool[0])


def quarterly_reported_revenues(rows: list[dict], fy_end: str) -> list[dict]:
    """Quarterly revenue facts belonging to the fiscal year that ends on fy_end."""
    end = date.fromisoformat(fy_end[:10])
    start = date(end.year - 1, end.month, end.day)
    out = []
    for row in rows:
        if row.get("period_type") not in {"quarter", "quarterly", "Q"}:
            continue
        if row.get("metric") not in {"营业收入", "revenue", "Revenues", "Revenue"}:
            continue
        if not row.get("end"):
            continue
        close = date.fromisoformat(str(row["end"])[:10])
        if start < close <= end:
            amount = _scaled(row)
            if amount is not None:
                out.append({"end": close.isoformat(), "amount": amount, "source": "reported"})
    out.sort(key=lambda item: item["end"])
    return out


def _scaled(row: dict) -> float | None:
    value = row.get("value")
    if value is None:
        return None
    return float(value)


def revenue_runrate_growth(
    *,
    base_revenue: float | None,
    reported_quarters: list[dict],
    guidance: dict | None,
    fiscal_quarters: int = 4,
) -> dict:
    """guidance.revenue_runrate.v1: reported + guided + flat-extrapolated remaining quarters."""
    if not base_revenue or base_revenue <= 0:
        return {"gap": "数据不可用：缺少基准年收入", "value": None}
    covered = list(reported_quarters)
    if guidance and guidance.get("mid") is not None and len(covered) < fiscal_quarters:
        covered.append({
            "end": guidance.get("period_label") or "guided",
            "amount": float(guidance["mid"]),
            "source": "guided",
        })
    while len(covered) < fiscal_quarters:
        if not covered:
            return {"gap": "数据不可用：没有已报或已指引的季度收入，无法外推", "value": None}
        covered.append({
            "end": "extrapolated",
            "amount": covered[-1]["amount"],
            "source": "extrapolated",
        })
    fy_revenue = sum(item["amount"] for item in covered[:fiscal_quarters])
    growth = fy_revenue / base_revenue - 1
    coverage = {
        "reported": sum(1 for item in covered[:fiscal_quarters] if item["source"] == "reported"),
        "guided": sum(1 for item in covered[:fiscal_quarters] if item["source"] == "guided"),
        "extrapolated": sum(1 for item in covered[:fiscal_quarters] if item["source"] == "extrapolated"),
        "quarters": covered[:fiscal_quarters],
        "fy_revenue": fy_revenue,
        "base_revenue": base_revenue,
    }
    return {"value": growth, "gap": None, "coverage": coverage, "rule": "guidance.revenue_runrate.v1"}


def gross_margin_target(model_margin: float | None, guidance: dict | None) -> dict:
    """guidance.gross_margin.v1: move into the guided interval; skip if already inside."""
    if not guidance or guidance.get("mid") is None:
        return {"gap": "数据不可用：没有可年化的毛利率指引", "value": None}
    low, high, mid = guidance["low"], guidance["high"], guidance["mid"]
    if model_margin is None:
        return {"value": mid, "gap": None, "rule": "guidance.gross_margin.v1"}
    if low is not None and high is not None and low <= model_margin <= high:
        return {"gap": None, "value": None, "inside_range": True, "rule": "guidance.gross_margin.v1"}
    if low is not None and model_margin < low:
        target = low
    elif high is not None and model_margin > high:
        target = high
    else:
        target = mid
    return {"value": target, "gap": None, "rule": "guidance.gross_margin.v1"}


def tax_rate_target(model_rate: float | None, guidance: dict | None, period: str | None) -> dict:
    """guidance.tax_rate.v1: only a full-year rate that matches FY+1; clamp to the interval."""
    if not guidance or guidance.get("mid") is None:
        return {"gap": "数据不可用：没有与 FY+1 匹配的全年税率指引", "value": None}
    if period and period not in {"fiscal_year", "full_year", None}:
        if guidance.get("period") not in {"fiscal_year", "full_year"}:
            return {"gap": "数据不可用：没有与 FY+1 匹配的全年税率指引", "value": None}
    if guidance.get("period") not in {None, "fiscal_year", "full_year"}:
        return {"gap": "数据不可用：没有与 FY+1 匹配的全年税率指引", "value": None}
    low, high, mid = guidance.get("low"), guidance.get("high"), guidance["mid"]
    if model_rate is None:
        return {"value": mid, "gap": None, "rule": "guidance.tax_rate.v1"}
    if low is not None and high is not None and low <= model_rate <= high:
        return {"gap": None, "value": None, "inside_range": True, "rule": "guidance.tax_rate.v1"}
    if low is not None and model_rate < low:
        target = low
    elif high is not None and model_rate > high:
        target = high
    else:
        target = mid
    return {"value": target, "gap": None, "rule": "guidance.tax_rate.v1"}


def derive_eps(revenue, gross_margin, opex, tax_rate, shares) -> dict:
    """Derive FY EPS from official revenue / margin / opex / tax / diluted shares."""
    missing = [name for name, value in (
        ("revenue", revenue), ("gross_margin", gross_margin), ("opex", opex),
        ("tax_rate", tax_rate), ("shares", shares),
    ) if not value]
    # margin or tax may be zero? tax 0 is possible; shares/revenue/opex must be truthy; margin can be 0
    missing = []
    if not revenue:
        missing.append("revenue")
    if gross_margin is None:
        missing.append("gross_margin")
    if not opex and opex != 0:
        missing.append("opex")
    if tax_rate is None:
        missing.append("tax_rate")
    if not shares:
        missing.append("shares")
    if missing:
        return {"gap": "数据不可用：倒推 EPS 缺少 " + "、".join(missing), "value": None}
    ebt = revenue * gross_margin - opex
    net = ebt * (1 - tax_rate)
    return {"value": net / shares, "pretax": ebt, "net": net, "gap": None}


def guidance_expired(filed: str | None, today: date | None = None, horizon_days: int = 120) -> bool:
    if not filed:
        return False
    today = today or date.today()
    try:
        stamp = date.fromisoformat(str(filed)[:10])
    except ValueError:
        try:
            stamp = datetime.fromisoformat(filed.replace("Z", "+00:00")).date()
        except ValueError:
            return False
    return (today - stamp).days > horizon_days
