"""Macro rates for assumption suggestions: FRED, Treasury fallback, FOMC RSS. No API key."""
from __future__ import annotations

import re
import threading
from datetime import date, datetime, timezone
from xml.etree import ElementTree as ET

import httpx

from app.services import cache as rate_cache

USER_AGENT = "Bread-terminal/1.0 (research; local terminal)"
FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
FOMC_RSS = "https://www.federalreserve.gov/feeds/press_monetary.xml"
TREASURY_CSV_BASE = (
    "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
    "daily-treasury-rates.csv"
)
TREASURY_CSV = (
    f"{TREASURY_CSV_BASE}?type=daily_treasury_yield_curve"
    "&field_tdr_date_value=all&_format=csv"
)


def treasury_year_csv_url(year: int) -> str:
    """Official Treasury daily yield-curve CSV for a single calendar year."""
    return (
        f"{TREASURY_CSV_BASE}?type=daily_treasury_yield_curve"
        f"&field_tdr_date_value={int(year)}&_format=csv"
    )
TTL_SECONDS = 3600
THRESHOLD_BP = 10
MIN_MOVE = 0.0005  # 5bp in decimal; smaller moves do not produce a target
COMMITTEE_DECISION = re.compile(r"The Committee decided to (?P<action>.+?)(?:\.|$)", re.I | re.S)
DISSENT = re.compile(r"\b(dissented|dissent)\b", re.I)
ACTION_CUT = re.compile(r"\b(lower|cut|reduce|decreas)\w*\b", re.I)
ACTION_HIKE = re.compile(r"\b(rais|increas|hike)\w*\b", re.I)
ACTION_HOLD = re.compile(r"\b(maintain|keep|leave|remain)\w*\b", re.I)
RANGE = re.compile(
    r"(?:to|at|of)\s+(?P<low>\d+(?:\.\d+)?)\s+(?:to|–|-)\s+(?P<high>\d+(?:\.\d+)?)\s+percent",
    re.I,
)

_CACHE_KEYS: set[str] = set()
_CACHE_KEYS_LOCK = threading.Lock()


class _LegacyCache(dict):
    def clear(self) -> None:
        with _CACHE_KEYS_LOCK:
            keys = list(_CACHE_KEYS)
            _CACHE_KEYS.clear()
        for key in keys:
            rate_cache.delete(key)
        super().clear()


_cache: dict = _LegacyCache()


def _store_macro(key: str, payload: dict) -> dict:
    rate_cache.set(key, payload, TTL_SECONDS)
    with _CACHE_KEYS_LOCK:
        _CACHE_KEYS.add(key)
    return payload
# Tests may replace this hook. Do not bind a live engine at import time.
fetch = None



def treasury_csv_urls(year: int | None = None) -> list[str]:
    """Prefer official year feeds; keep the legacy all-years URL as a last resort."""
    if year is None:
        year = datetime.now(timezone.utc).year
    return [
        treasury_year_csv_url(year),
        treasury_year_csv_url(year - 1),
        TREASURY_CSV,
    ]

def _default_fetch(url: str, timeout: float = 10.0) -> str:
    response = httpx.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout, follow_redirects=True)
    response.raise_for_status()
    return response.text


def _get(url: str, timeout: float = 10.0) -> str:
    hook = fetch if fetch is not None else _default_fetch
    try:
        return hook(url, timeout)
    except TypeError:
        return hook(url)


def _normalize_mixed(text: str) -> str:
    return re.sub(
        r"(\d+)\s*[-]\s*(\d+)\s*/\s*(\d+)",
        lambda m: str(int(m.group(1)) + int(m.group(2)) / int(m.group(3))),
        text,
    )


def parse_percent_token(token: str) -> float | None:
    token = (token or "").strip()
    mixed = re.fullmatch(r"(\d+)\s*[-\s]\s*(\d+)\s*/\s*(\d+)", token)
    if mixed:
        return int(mixed.group(1)) + int(mixed.group(2)) / int(mixed.group(3))
    try:
        return float(token)
    except ValueError:
        return None


def parse_fred_csv(text: str) -> list[tuple[str, float]]:
    rows: list[tuple[str, float]] = []
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) < 2:
        return rows
    for line in lines[1:]:
        parts = [part.strip() for part in line.split(",")]
        if len(parts) < 2 or not parts[1] or parts[1] == ".":
            continue
        try:
            rows.append((parts[0], float(parts[1])))
        except ValueError:
            continue
    return rows


def latest(rows: list[tuple[str, float]]) -> dict | None:
    if not rows:
        return None
    date, percent = rows[-1]
    return {"date": date, "percent": percent, "value": percent / 100.0}


def parse_treasury_date(value: str) -> date | None:
    token = (value or "").strip().strip('"')
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y"):
        try:
            return datetime.strptime(token, fmt).date()
        except ValueError:
            continue
    return None


def parse_treasury_csv(text: str) -> list[tuple[str, float]]:
    """Daily Treasury yield CSV; looks for a 10 Yr column."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) < 2:
        return []
    header = [part.strip().strip('"') for part in lines[0].split(",")]
    index = next(
        (i for i, name in enumerate(header) if re.search(r"10\s*(yr|year)", name, re.I)),
        None,
    )
    date_index = next(
        (i for i, name in enumerate(header) if re.search(r"date", name, re.I)),
        0,
    )
    if index is None:
        return []
    parsed: list[tuple[date, float]] = []
    for line in lines[1:]:
        parts = [part.strip().strip('"') for part in line.split(",")]
        if len(parts) <= max(index, date_index) or not parts[index] or parts[index] == "N/A":
            continue
        day = parse_treasury_date(parts[date_index])
        if day is None:
            continue
        try:
            parsed.append((day, float(parts[index])))
        except ValueError:
            continue
    parsed.sort(key=lambda item: item[0])
    return [(day.isoformat(), value) for day, value in parsed]


def parse_fomc_rss(text: str) -> list[dict]:
    root = ET.fromstring(text)
    items = []
    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        pub = (item.findtext("pubDate") or item.findtext("{http://purl.org/dc/elements/1.1/}date") or "").strip()
        description = (item.findtext("description") or "").strip()
        items.append({"title": title, "url": link, "published": pub, "description": description})
    return items


def extract_committee_decision(text: str) -> dict | None:
    """Parse the FOMC policy sentence; ignore dissent language."""
    if not text:
        return None
    sentences = re.split(r"(?<=[.!?])\s+", text)
    kept = " ".join(sentence for sentence in sentences if not DISSENT.search(sentence))
    match = COMMITTEE_DECISION.search(kept) or COMMITTEE_DECISION.search(text)
    if not match:
        return None
    clause = match.group(0)
    if DISSENT.search(clause):
        return None
    normalized = _normalize_mixed(clause)
    rng = RANGE.search(normalized)
    low = high = None
    if rng:
        low = parse_percent_token(rng.group("low"))
        high = parse_percent_token(rng.group("high"))
    if ACTION_CUT.search(clause):
        action = "cut"
    elif ACTION_HIKE.search(clause):
        action = "hike"
    elif ACTION_HOLD.search(clause):
        action = "hold"
    else:
        action = "other"
    return {
        "action": action,
        "excerpt": clause.strip()[:300],
        "lower_percent": low,
        "upper_percent": high,
        "lower": None if low is None else low / 100.0,
        "upper": None if high is None else high / 100.0,
    }


def as_decimal(value: float | None, cell_format: str = "") -> float | None:
    """Convert a model cell to a decimal rate (0.0469). Percent format or values < 1 stay decimal."""
    if value is None or not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    value = float(value)
    if "%" in (cell_format or "") or abs(value) < 1:
        return value
    return value / 100.0


def to_cell_unit(decimal_value: float, model_value: float, cell_format: str = "") -> float:
    if "%" in (cell_format or "") or abs(model_value) < 1:
        return decimal_value
    return decimal_value * 100.0


def round_bp(decimal_value: float) -> float:
    return round(decimal_value * 10000) / 10000


def _series(series_id: str) -> dict | None:
    return latest(parse_fred_csv(_get(FRED_CSV.format(series_id=series_id))))


def _ust10y() -> dict:
    errors = []
    try:
        point = _series("DGS10")
        if point:
            return {**point, "source": "FRED DGS10", "error": None}
        errors.append("FRED DGS10 无有效观测")
    except Exception as exc:
        errors.append(f"FRED DGS10 不可用: {type(exc).__name__}")
    year = datetime.now(timezone.utc).year
    treasury_urls = treasury_csv_urls(year)
    for url in treasury_urls:
        try:
            point = latest(parse_treasury_csv(_get(url)))
            if point:
                return {**point, "source": "US Treasury daily yield curve", "error": None}
        except Exception as exc:
            errors.append(f"美国财政部收益率曲线不可用: {type(exc).__name__}")
            continue
    errors.append("美国财政部收益率曲线无有效观测")
    return {"date": None, "percent": None, "value": None, "source": None,
            "error": "；".join(errors) or "数据不可用：10 年期美债收益率"}


def _fed_funds() -> dict:
    try:
        upper = _series("DFEDTARU")
        lower = _series("DFEDTARL")
        if not upper and not lower:
            return {"error": "数据不可用：联邦基金目标区间", "upper": None, "lower": None,
                    "date": None, "source": "FRED DFEDTARU/DFEDTARL"}
        date = (upper or lower)["date"]
        return {
            "upper": upper["value"] if upper else None,
            "lower": lower["value"] if lower else None,
            "upper_percent": upper["percent"] if upper else None,
            "lower_percent": lower["percent"] if lower else None,
            "date": date,
            "source": "FRED DFEDTARU/DFEDTARL",
            "error": None,
        }
    except Exception as exc:
        return {"error": f"数据不可用：联邦基金目标区间 ({type(exc).__name__})", "upper": None,
                "lower": None, "date": None, "source": "FRED DFEDTARU/DFEDTARL"}


def china_10y() -> dict | None:
    """Optional domestic 10Y. A missing series is a gap, not a US-Treasury substitute."""
    try:
        from app.providers import eastmoney
        getter = getattr(eastmoney, "get_china_10y", None) or getattr(eastmoney, "china_bond_10y", None)
        if getter is None:
            return None
        point = getter()
        if not point:
            return None
        if isinstance(point, dict):
            return point
        return {"percent": float(point), "value": float(point) / 100.0, "source": "eastmoney"}
    except Exception:
        return None


def load_statement_decision(item: dict) -> dict:
    decision = extract_committee_decision(item.get("description") or item.get("title") or "")
    if decision or not item.get("url"):
        return {**item, "decision": decision}
    try:
        body = _get(item["url"])
        text = re.sub(r"<script[\s\S]*?</script>", " ", body, flags=re.I)
        text = re.sub(r"<style[\s\S]*?</style>", " ", text, flags=re.I)
        text = re.sub(r"<[^>]+>", " ", text)
        text = re.sub(r"\s+", " ", text)
        decision = extract_committee_decision(text)
    except Exception:
        decision = None
    return {**item, "decision": decision}


def get_events(refresh: bool = False, limit: int = 8) -> dict:
    key = "macro_rates:events"
    if not refresh:
        cached = rate_cache.get(key)
        if cached is not None:
            return cached
    try:
        items = [load_statement_decision(item) for item in parse_fomc_rss(_get(FOMC_RSS))[:limit]]
        payload = {
            "data_available": bool(items),
            "items": items,
            "error": None if items else "美联储货币政策 RSS 无条目",
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
        }
    except Exception as exc:
        payload = {
            "data_available": False,
            "items": [],
            "error": f"数据不可用：FOMC 新闻稿 ({type(exc).__name__})",
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
        }
    return _store_macro(key, payload)


def get_rates(currency: str = "USD", refresh: bool = False) -> dict:
    currency = (currency or "USD").upper()
    key = f"macro_rates:rates:{currency}"
    if not refresh:
        cached = rate_cache.get(key)
        if cached is not None:
            return cached
    ust = _ust10y()
    fed = _fed_funds()
    domestic = china_10y() if currency == "CNY" else None
    payload = {
        "currency": currency,
        "ust10y": ust,
        "fed_funds": fed,
        "china_10y": domestic,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "ttl_seconds": TTL_SECONDS,
        "error": None,
    }
    if currency == "CNY" and not domestic:
        payload["error"] = "数据不可用：人民币模型缺少中国国债收益率，未套用美债"
    elif ust.get("error") and currency != "CNY":
        payload["error"] = ust["error"]
    return _store_macro(key, payload)


def _gap(producer, cell_key_name, reason, currency, revision, evidence=None):
    return {
        "producer": producer,
        "rule": f"{producer}.gap.v1",
        "cell_key_name": cell_key_name,
        "event_key": f"{producer}:gap:{cell_key_name}:{reason}",
        "group_id": None,
        "before": None,
        "after": None,
        "formula": None,
        "gap": reason,
        "evidence": evidence or {},
        "revision": revision,
        "currency": currency,
    }


def macro_suggestions(
    *,
    rf: float | None,
    kd: float | None,
    debt_weight: float | None,
    rf_format: str = "",
    kd_format: str = "",
    currency: str = "USD",
    rates: dict | None = None,
    events: dict | None = None,
    threshold_bp: int = THRESHOLD_BP,
    revision: int = 0,
) -> list[dict]:
    """Pure producer: return suggestion payloads, never write the workbook."""
    currency = (currency or "USD").upper()
    rates = rates if rates is not None else get_rates(currency)
    events = events if events is not None else get_events()
    out: list[dict] = []
    if currency not in {"USD"}:
        out.append(_gap("macro.ust10y", "rf", rates.get("error") or "数据不可用：无对应国债曲线，未套用美债",
                        currency, revision))
        return out
    ust = rates.get("ust10y") or {}
    market_rf = ust.get("value")
    model_rf = as_decimal(rf, rf_format)
    if market_rf is None:
        out.append(_gap("macro.ust10y", "rf", ust.get("error") or "数据不可用：10 年期美债收益率",
                        currency, revision, evidence=ust))
        return out
    if model_rf is None:
        out.append(_gap("macro.ust10y", "rf", "数据不可用：模型未提供无风险利率",
                        currency, revision, evidence=ust))
        return out
    suggested = round_bp(market_rf)
    delta = suggested - model_rf
    event_date = ust.get("date") or ""
    fingerprint = f"macro.ust10y:DGS10:{event_date}:{suggested:.4f}"
    if abs(delta) + 1e-12 >= threshold_bp / 10000 and abs(delta) + 1e-12 >= MIN_MOVE:
        group = f"macro.ust10y:{event_date}"
        out.append({
            "producer": "macro.ust10y",
            "rule": "macro.ust10y.rf.v1",
            "cell_key_name": "rf",
            "event_key": fingerprint,
            "group_id": group,
            "before": rf,
            "after": to_cell_unit(suggested, rf, rf_format),
            "formula": f"Rf' = round(DGS10, 1bp) = {suggested * 100:.2f}%；相对模型 {delta * 10000:.0f}bp，阈值 {threshold_bp}bp",
            "evidence": {"ust10y": ust, "source_url": FRED_CSV.format(series_id="DGS10")},
            "revision": revision,
            "currency": currency,
        })
        model_kd = as_decimal(kd, kd_format)
        weight = as_decimal(debt_weight) if debt_weight is not None else None
        if weight and weight > 0 and model_kd is not None:
            kd_suggested = round_bp(model_kd + delta)
            if abs(kd_suggested - model_kd) >= MIN_MOVE:
                out.append({
                    "producer": "macro.ust10y",
                    "rule": "macro.ust10y.kd.v1",
                    "cell_key_name": "kd",
                    "event_key": f"macro.ust10y:DGS10:{event_date}:kd:{kd_suggested:.4f}",
                    "group_id": group,
                    "before": kd,
                    "after": to_cell_unit(kd_suggested, kd, kd_format),
                    "formula": f"Kd' = Kd + (Rf' - Rf)，同方向调整 {delta * 10000:.0f}bp",
                    "evidence": {"ust10y": ust, "source_url": FRED_CSV.format(series_id="DGS10")},
                    "revision": revision,
                    "currency": currency,
                })
    decision = next((item.get("decision") for item in events.get("items", []) if item.get("decision")), None)
    latest_event = next((item for item in events.get("items", []) if item.get("decision")), None)
    fed = rates.get("fed_funds") or {}
    if decision and decision.get("action") in {"cut", "hike"}:
        out.append({
            "producer": "macro.ust10y",
            "rule": "macro.fomc.decision.v1",
            "cell_key_name": None,
            "event_key": "macro.fomc:" + str((latest_event or {}).get("published") or (latest_event or {}).get("url") or decision.get("excerpt", "")[:80]),
            "group_id": None,
            "before": None,
            "after": None,
            "formula": None,
            "gap": None,
            "evidence": {"decision": decision, "fed_funds": fed, "url": (latest_event or {}).get("url"),
                         "title": (latest_event or {}).get("title")},
            "revision": revision,
            "currency": currency,
            "notice": f"FOMC {decision['action']}：{decision.get('excerpt')}",
        })
    return out
