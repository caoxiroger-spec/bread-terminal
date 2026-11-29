"""Dated public references, not model writes. Five-minute checks with disk-backed last success."""

from __future__ import annotations

import csv
import io
import json
import math
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from urllib.parse import quote

import httpx

from app.config import settings
from app.services import filing_facts
from app.services import workbook_workspace as workspace

ERP_URL = "https://pages.stern.nyu.edu/adamodar/New_Home_Page/datafile/histimpl.html"
GDP_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=GDP"
CACHE_PATH = settings.resolved_data_dir() / "public_assumption_sources.json"
TTL = 300
_cache = {}
_lock = threading.RLock()
_key_locks = {}
_loaded = False
_warming = False
_stop = threading.Event()


def now():
    return datetime.now(timezone.utc).isoformat()


def fetch(url):
    headers = {
        "User-Agent": settings.sec_user_agent
        if "sec.gov" in url
        else "Mozilla/5.0 Bread-terminal public financial research"
    }
    response = httpx.get(
        url, headers=headers, timeout=httpx.Timeout(18, connect=5), follow_redirects=True
    )
    response.raise_for_status()
    return response.text


def cached(key, loader, refresh=False):
    global _loaded
    with _lock:
        if not _loaded:
            try:
                _cache.update(json.loads(CACHE_PATH.read_text()))
            except (OSError, ValueError, TypeError):
                pass
            _loaded = True
        mutex = _key_locks.setdefault(key, threading.Lock())
    with mutex:
        with _lock:
            old = _cache.get(key)
        try:
            age = (
                (
                    datetime.now(timezone.utc) - datetime.fromisoformat(old["last_checked_at"])
                ).total_seconds()
                if old
                else TTL + 1
            )
        except (ValueError, KeyError, TypeError):
            age = TTL + 1
        if old and not refresh and 0 <= age < TTL:
            return {**old, "cache_confirmed": True}
        checked = now()
        try:
            payload = loader()
            if not isinstance(payload, dict):
                raise ValueError("解析未返回结构化数据")
            if "references" in payload:
                new_refs = {
                    k: {**v, "component_retrieved_at": checked}
                    for k, v in payload["references"].items()
                }
                for name, previous in (old or {}).get("references", {}).items():
                    if name not in new_refs:
                        new_refs[name] = {
                            **previous,
                            "component_retrieved_at": previous.get("component_retrieved_at")
                            or (old or {}).get("retrieved_at"),
                            "component_stale": True,
                            "component_error": "本次公开源缺失该组成项，保留上次成功观测",
                        }
                payload = {**payload, "references": new_refs}
            data = {
                **payload,
                "retrieved_at": checked,
                "last_checked_at": checked,
                "stale": False,
                "error": None,
            }
        except Exception as exc:
            message = f"公开源读取或解析失败：{type(exc).__name__}: {str(exc)[:160]}"
            if old and old.get("retrieved_at"):
                data = {**old, "last_checked_at": checked, "stale": True, "error": message}
            else:
                data = {
                    "value": None,
                    "last_checked_at": checked,
                    "retrieved_at": None,
                    "stale": True,
                    "error": message,
                }
        with _lock:
            _cache[key] = data
            CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
            temporary = CACHE_PATH.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
            temporary.write_text(json.dumps(_cache, ensure_ascii=False, allow_nan=False))
            temporary.replace(CACHE_PATH)
        return dict(data)


class HTMLTable(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.row = None
        self.cell = None
        self.text = []

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        if tag in {"td", "th"}:
            self.cell = []

    def handle_data(self, text):
        self.text.append(text)
        if self.cell is not None:
            self.cell.append(text)

    def handle_endtag(self, tag):
        if tag in {"td", "th"} and self.cell is not None and self.row is not None:
            self.row.append(" ".join(" ".join(self.cell).split()))
            self.cell = None
        if tag == "tr" and self.row:
            self.rows.append(self.row)
            self.row = None


def parse_erp(text):
    html = HTMLTable()
    html.feed(text)
    header = next(row for row in html.rows if any("Implied ERP" in c and "FCFE" in c for c in row))
    index = next(i for i, c in enumerate(header) if "Implied ERP" in c and "FCFE" in c)
    candidates = []
    for row in html.rows:
        if len(row) <= index or not re.fullmatch(r"20\d{2}|19\d{2}", row[0]):
            continue
        if int(row[0]) >= date.today().year:
            continue
        number = re.fullmatch(r"([\d.]+)%", row[index])
        if number:
            candidates.append((int(row[0]), float(number[1]) / 100))
    year, value = max(candidates)
    publication = re.search(r"Date\s*:\s*([A-Za-z]+\s+20\d{2})", " ".join(html.text))
    return {
        "value": value,
        "observed_at": f"{year}-12-31",
        "period": f"{year}年末美国市场隐含ERP（FCFE）",
        "published_at": publication[1] if publication else None,
        "unit": "ratio",
        "frequency": "年度数据集；按源站发布更新",
        "source": "NYU Stern / Aswath Damodaran",
        "source_url": ERP_URL,
        "method": "取最新年度 Implied ERP (FCFE)，美国市场基础风险溢价，不含非美国家风险溢价；非每日行情",
        "can_adopt": True,
    }


def parse_gdp(text):
    rows = []
    for row in csv.reader(io.StringIO(text)):
        try:
            day = date.fromisoformat(row[0])
            value = float(row[1])
            if day <= date.today() and value > 0:
                rows.append((day, value))
        except (ValueError, IndexError):
            pass
    end, value = max(rows)
    start = next(
        (point for point in rows if point[0].year == end.year - 10 and point[0].month == end.month),
        None,
    )
    if not start:
        raise ValueError("缺少同季度10年前GDP")
    cagr = (value / start[1]) ** 0.1 - 1
    return {
        "value": cagr,
        "observed_at": end.isoformat(),
        "period": f"{start[0]}至{end}，10年名义GDP复合增速",
        "unit": "ratio",
        "frequency": "季度；最新可用BEA发布",
        "source": "BEA nominal GDP via FRED",
        "source_url": GDP_URL,
        "method": f"(GDP_end / GDP_start)^(1/10)-1；{value}/{start[1]}，原单位十亿美元/季调年率。历史长期增长参照，不是永续增长预测或央行承诺",
        "can_adopt": False,
    }


def chart_symbol(ticker):
    return {"BRK.B": "BRK-B"}.get(ticker, ticker)


def get_chart(symbol):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(symbol, safe='')}?range=5y&interval=1wk"
    body = json.loads(fetch(url))["chart"]["result"][0]
    if body.get("meta", {}).get("symbol", "").upper() != symbol.upper():
        raise ValueError("价格序列证券标识不一致")
    adjusted = body["indicators"].get("adjclose", [{}])[0].get("adjclose")
    if not adjusted:
        raise ValueError("缺复权价格；不使用未复权序列替代")
    prices = []
    for timestamp, value in zip(body["timestamp"], adjusted):
        if isinstance(value, (int, float)) and math.isfinite(value) and value > 0:
            prices.append(
                [datetime.fromtimestamp(timestamp, timezone.utc).date().isoformat(), value]
            )
    meta = body["meta"]
    return {
        "prices": prices,
        "price": meta.get("regularMarketPrice"),
        "price_time": meta.get("regularMarketTime"),
        "currency": meta.get("currency"),
        "source_url": url,
    }


def beta_reference(stock, benchmark):
    today = date.today()
    current_week = today - timedelta(days=today.weekday())

    def weeks(points):
        return {
            date.fromisoformat(day) - timedelta(days=date.fromisoformat(day).weekday()): value
            for day, value in points
            if date.fromisoformat(day) < current_week
        }

    a = weeks(stock.get("prices", []))
    b = weeks(benchmark.get("prices", []))
    keys = sorted(set(a) & set(b))
    pairs = []
    for previous, current in zip(keys, keys[1:]):
        if (current - previous).days == 7:
            pairs.append((a[current] / a[previous] - 1, b[current] / b[previous] - 1))
    if len(pairs) < 104:
        raise ValueError("5年周度回归有效配对少于104，不计算Beta")
    stock_mean = sum(p[0] for p in pairs) / len(pairs)
    market_mean = sum(p[1] for p in pairs) / len(pairs)
    variance = sum((p[1] - market_mean) ** 2 for p in pairs)
    if variance <= 0:
        raise ValueError("基准方差为零")
    value = sum((s - stock_mean) * (m - market_mean) for s, m in pairs) / variance
    end = keys[-1] + timedelta(days=4)
    return {
        "value": value,
        "observed_at": end.isoformat(),
        "period": f"{keys[0]}至{end}",
        "unit": "x",
        "source": "Yahoo Finance public chart / 自算OLS",
        "source_url": stock.get("source_url"),
        "benchmark_source_url": benchmark.get("source_url"),
        "frequency": "每个已结束交易周；进入页面按5分钟缓存确认",
        "method": f"5年周度复权价格简单收益率，基准S&P500 (^GSPC)，OLS带截距；Beta=Cov(Ri,Rm)/Var(Rm)；{len(pairs)}个同周样本，剔除未结束本周，未做Blume调整",
        "sample_count": len(pairs),
        "can_adopt": True,
    }


def entries(facts, tags, unit="USD", namespace="us-gaap"):
    out = []
    for priority, tag in enumerate(tags):
        for row in facts.get(namespace, {}).get(tag, {}).get("units", {}).get(unit, []):
            if row.get("form") not in {"10-Q", "10-K", "10-Q/A", "10-K/A", "20-F", "20-F/A", "6-K"}:
                continue
            if not isinstance(row.get("val"), (int, float)) or not math.isfinite(row["val"]):
                continue
            if (
                row.get("end", "9999") > date.today().isoformat()
                or row.get("filed", "9999") > date.today().isoformat()
            ):
                continue
            out.append({**row, "tag": tag, "priority": priority})
    return sorted(
        out,
        key=lambda x: (x.get("end", ""), x.get("filed", ""), x.get("start", ""), -x["priority"]),
        reverse=True,
    )


def debts(facts, unit):
    # Total LongTermDebt includes current portion: never add it again.
    total = entries(facts, ["LongTermDebt"], unit)
    noncurrent = entries(facts, ["LongTermDebtNoncurrent"], unit)
    current = entries(facts, ["LongTermDebtCurrent", "DebtCurrent"], unit)
    by_date = {}
    for row in total:
        by_date.setdefault(row["end"], row)
    for row in noncurrent:
        c = next((c for c in current if c["end"] == row["end"]), None)
        if c and (
            row["end"] not in by_date or row.get("filed", "") > by_date[row["end"]].get("filed", "")
        ):
            by_date[row["end"]] = {
                **row,
                "val": row["val"] + c["val"],
                "tag": row["tag"] + "+" + c["tag"],
            }
    return sorted(by_date.values(), key=lambda x: x["end"], reverse=True)


def financial_references(body, cik, currency, stock):
    if str(body.get("cik", "")).zfill(10) != str(cik).zfill(10):
        raise ValueError("SEC公司身份不一致")
    facts = body.get("facts", {})
    unit = currency
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{str(cik).zfill(10)}.json"

    def ref(value, row, method, adopt=False):
        return {
            "value": value,
            "observed_at": row.get("end"),
            "published_at": row.get("filed"),
            "period": f"{row.get('start', '期末')} 至 {row.get('end')}",
            "unit": "ratio",
            "source": "SEC companyfacts / 公司已提交XBRL",
            "source_url": url,
            "filing_url": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{row.get('accn', '').replace('-', '')}/{row.get('accn', '')}-index.html",
            "frequency": "财报按季/年；重述以最新申报为准",
            "method": method,
            "can_adopt": adopt,
        }

    out = {}
    tax = entries(facts, ["IncomeTaxExpenseBenefit", "IncomeTaxExpenseContinuingOperations"], unit)
    pretax = entries(
        facts,
        [
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
            "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
        ],
        unit,
    )
    for t in tax:
        p = next(
            (
                p
                for p in pretax
                if p.get("start") == t.get("start")
                and p["end"] == t["end"]
                and p.get("accn") == t.get("accn")
                and p["val"] > 0
            ),
            None,
        )
        if p:
            out["tax_rate"] = ref(
                t["val"] / p["val"],
                t,
                f"GAAP本期有效税率=所得税费用{t['val']} / 同期税前利润{p['val']} {unit}；同报告期/同申报。不是法定税率或未来税率指引，不自动改预测税率。",
            )
            break
    debt = debts(facts, unit)
    if debt:
        end = debt[0]
        out["debt_value"] = {
            **ref(
                end["val"],
                end,
                f"已披露有息债务账面值；{end['tag']}，可能不含单列短期借款/租赁；不是全部负债或债券市值",
            ),
            "unit": unit,
        }
        interest = entries(
            facts,
            [
                "InterestExpenseNonoperating",
                "InterestExpense",
                "InterestAndDebtExpense",
                "InterestExpenseDebt",
            ],
            unit,
        )
        for expense in interest:
            if not expense.get("start") or expense["end"] != end["end"]:
                continue
            duration = (
                date.fromisoformat(expense["end"]) - date.fromisoformat(expense["start"])
            ).days + 1
            opening = next(
                (
                    r
                    for r in debt
                    if abs(
                        (date.fromisoformat(r["end"]) - date.fromisoformat(expense["start"])).days
                    )
                    <= 7
                ),
                None,
            )
            if not opening or not 70 <= duration <= 400 or expense["val"] < 0:
                continue
            average = (opening["val"] + end["val"]) / 2
            if average <= 0:
                continue
            out["kd"] = ref(
                expense["val"] * 365 / duration / average,
                expense,
                f"已报告利息费用年化/期初末平均有息债务：{expense['val']}×365/{duration}/(({opening['val']}+{end['val']})/2) {unit}；历史账面融资成本，不是新增债券到期收益率，不据此自动改前瞻Kd。",
            )
            break
    share_rows = entries(facts, ["EntityCommonStockSharesOutstanding"], "shares", "dei")
    price = stock.get("price")
    price_time = stock.get("price_time")
    if (
        share_rows
        and share_rows[0].get("form") in {"10-K", "10-Q", "10-K/A", "10-Q/A"}
        and isinstance(price, (float, int))
        and price > 0
        and stock.get("currency") == currency
        and price_time
    ):
        shares = share_rows[0]
        price_date = datetime.fromtimestamp(price_time, timezone.utc).date()
        if (
            0 <= (date.today() - price_date).days <= 7
            and 0 <= (date.today() - date.fromisoformat(shares["end"])).days <= 200
        ):
            equity = price * shares["val"]
            out["equity_value"] = {
                **ref(
                    equity,
                    shares,
                    f"Yahoo最新价{price} {currency}（{price_date}）×SEC期末普通股{shares['val']}股（{shares['end']}）。混合日期估算市值，非实时股本；ADR/ADS口径未校准的不采纳。",
                ),
                "unit": currency,
                "price_source_url": stock.get("source_url"),
            }
            if debt and (date.today() - date.fromisoformat(debt[0]["end"])).days <= 200:
                out["debt_weight"] = ref(
                    debt[0]["val"] / (debt[0]["val"] + equity),
                    debt[0],
                    f"D/(D+E)；D={debt[0]['val']} {currency}（财报{debt[0]['end']}）；E={price}×{shares['val']}={equity} {currency}（股价{price_date}）。债务账面值+估算权益市值，非双边市值权重，不自动改目标资本结构。",
                )
    return {"references": out, "source_url": url, "value": len(out)}


def attach_status(reference, cache_entry, max_age):
    result = {
        **reference,
        **{
            key: cache_entry.get(key)
            for key in ("retrieved_at", "last_checked_at", "stale", "error")
        },
    }
    if reference.get("component_retrieved_at"):
        result["retrieved_at"] = reference["component_retrieved_at"]
    if reference.get("component_stale"):
        result["stale"] = True
        result["error"] = reference.get("component_error")
    try:
        age = (date.today() - date.fromisoformat(str(reference.get("observed_at"))[:10])).days
        if age < 0 or age > max_age:
            result["stale"] = True
            result["error"] = f"观测日超出此口径允许时效（{max_age}天），仅保留上次值，禁止采纳"
    except (ValueError, TypeError):
        result["stale"] = True
        result["error"] = "缺少可核对观测日，禁止采纳"
    if result.get("stale"):
        result["can_adopt"] = False
    return result


def gap(message, url=None):
    return {
        "value": None,
        "unit": "ratio",
        "source_url": url,
        "method": message,
        "error": message,
        "stale": True,
        "can_adopt": False,
        "last_checked_at": now(),
        "retrieved_at": None,
        "frequency": "暂无可靠可解析公开数据",
    }


def references(ticker, currency, refresh=False):
    def erp():
        return cached("erp:us:fcfe", lambda: parse_erp(fetch(ERP_URL)), refresh)

    def gdp():
        return cached("gdp:us:10ycagr", lambda: parse_gdp(fetch(GDP_URL)), refresh)

    def stock():
        return cached(
            "chart:" + chart_symbol(ticker), lambda: get_chart(chart_symbol(ticker)), refresh
        )

    def benchmark():
        return cached("chart:^GSPC", lambda: get_chart("^GSPC"), refresh)

    if _stop.is_set():
        return {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = {
            name: pool.submit(fn)
            for name, fn in (("erp", erp), ("g", gdp), ("stock", stock), ("benchmark", benchmark))
        }
        data = {name: job.result() for name, job in jobs.items()}
    out = {}
    if currency == "USD":
        out["erp"] = (
            attach_status(data["erp"], data["erp"], 550)
            if data["erp"].get("value") is not None
            else gap(data["erp"].get("error"), ERP_URL)
        )
        out["g"] = (
            attach_status(data["g"], data["g"], 200)
            if data["g"].get("value") is not None
            else gap(data["g"].get("error"), GDP_URL)
        )
        try:
            beta = beta_reference(data["stock"], data["benchmark"])
            stale = any(data[k].get("stale") for k in ("stock", "benchmark"))
            out["beta"] = attach_status(
                beta,
                {
                    **data["stock"],
                    "stale": stale,
                    "error": data["stock"].get("error") or data["benchmark"].get("error"),
                },
                21,
            )
        except (ValueError, KeyError, TypeError) as exc:
            out["beta"] = gap(str(exc), data["stock"].get("source_url"))
    else:
        out["erp"] = gap("未接入对应市场ERP/国家风险溢价；美国ERP不可直接替代本币风险溢价", ERP_URL)
        out["g"] = gap("未接入本币经济体的长期名义GDP参照；未以美国GDP代替", GDP_URL)
        out["beta"] = gap("未接入本币匹配基准及ADR/ADS口径验证；不使用标普500回归冒充本地Beta")
    cik = filing_facts.resolve_cik(ticker)
    if cik:
        url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{str(cik).zfill(10)}.json"
        financial = cached(
            f"financial:v2:{ticker}:{currency}",
            lambda: financial_references(json.loads(fetch(url)), cik, currency, data["stock"]),
            refresh,
        )
        for key, reference in financial.get("references", {}).items():
            provenance = financial
            if key in {"debt_weight", "equity_value"} and data["stock"].get("stale"):
                provenance = {
                    **financial,
                    "stale": True,
                    "error": data["stock"].get("error") or "价格序列刷新失败，市值参照保留上次观测",
                }
            out[key] = attach_status(reference, provenance, 200)
        for key in ("tax_rate", "kd", "debt_weight", "debt_value", "equity_value"):
            out.setdefault(
                key,
                gap(
                    financial.get("error")
                    or "SEC缺匹配币种、报告期或组成项；不拼接不同报告期/币种",
                    url,
                ),
            )
    else:
        for key in ("tax_rate", "kd", "debt_weight", "debt_value", "equity_value"):
            out[key] = gap(
                "暂无可核实SEC发行人匹配，不使用其他公司的财报", "https://www.sec.gov/edgar/search/"
            )
    return out


def add_public_references(ticker, currency, rows, rates, source, refresh=False):
    from app.services.assumption_foundation import field_key

    refs = references(ticker, currency, refresh)
    rate = rates.get("ust10y") if currency == "USD" else rates.get("china_10y")

    def rf_loader():
        if not rate or rate.get("value") is None:
            raise ValueError("对应币种10Y不可用；不跨币种替代")
        return {
            "value": rate["value"],
            "observed_at": rate.get("date"),
            "unit": "ratio",
            "frequency": "国债交易日每日",
            "source": rate.get("source"),
            "source_url": "https://fred.stlouisfed.org/series/DGS10"
            if currency == "USD"
            else rate.get("source_url"),
            "method": "10年期本币国债收益率；不是联邦基金目标利率，达到10bp偏离才生成独立调整建议",
            "can_adopt": False,
        }

    point = cached("rf:" + currency, rf_loader, refresh)
    refs["rf"] = (
        attach_status(point, point, 7)
        if point.get("value") is not None
        else gap(point.get("error"))
    )
    # Formula references use only public components; missing ones never fall back to model constants.
    required = ("rf", "erp", "beta", "kd", "tax_rate", "debt_weight")
    values = {key: refs[key].get("value") for key in required}
    ke_keys = ("rf", "erp", "beta")

    def usable(keys):
        return all(
            isinstance(values[k], (int, float))
            and math.isfinite(values[k])
            and not refs[k].get("stale")
            for k in keys
        )

    if usable(ke_keys):
        cases = {"bear": {}, "base": {}, "bull": {}}
        for row in rows:
            key = field_key(row.get("label", ""))
            if (
                key in values
                and isinstance(values[key], (int, float))
                and not refs[key].get("stale")
                and not row.get("formula")
            ):
                cases["base"][row["key"]] = {
                    "value": values[key],
                    "source": "public_reference_only",
                }
        try:
            calculation = workspace.calculate(ticker, cases)
            for row in rows:
                key = field_key(row.get("label", ""))
                if key not in {"ke", "wacc"} or not row.get("formula"):
                    continue
                input_keys = ke_keys if key == "ke" else required
                if not usable(input_keys):
                    continue
                value = calculation["cases"]["base"]["values"].get(row["key"])
                if not isinstance(value, (float, int)):
                    continue
                refs[key] = {
                    "value": value,
                    "unit": "ratio",
                    "source": "原工作簿公式 + 本页公开组件",
                    "source_url": refs["rf"].get("source_url"),
                    "observed_at": min(str(refs[k].get("observed_at")) for k in input_keys),
                    "period": "混合观测日，逐项输入如下；非同日市场报价",
                    "frequency": "随公开组件更新重算",
                    "retrieved_at": now(),
                    "last_checked_at": now(),
                    "stale": False,
                    "can_adopt": False,
                    "method": row["formula"]
                    + (
                        "；仅使用本页公开Rf、ERP、Beta，按原公式计算；不是独立股权成本市价，不自动覆盖模型公式。"
                        if key == "ke"
                        else "；完全使用公开组件，历史季度税率/账面Kd/混合市值权重仅作情景参照，不自动替代模型预测假设。"
                    ),
                    "inputs": {
                        k: {
                            "value": values[k],
                            "source": refs[k].get("source"),
                            "source_url": refs[k].get("source_url"),
                            "observed_at": refs[k].get("observed_at"),
                            "method": refs[k].get("method"),
                        }
                        for k in input_keys
                    },
                }
        except Exception as exc:
            for key in ("ke", "wacc"):
                refs[key] = gap(f"原模型公式参照计算失败：{type(exc).__name__}")
    for key in ("ke", "wacc"):
        refs.setdefault(key, gap("公开组件不全或已过期，未用工作簿旧参数填补公式参照"))
    result = []
    for row in rows:
        key = field_key(row.get("label", ""))
        if row.get("label", "").startswith("有息负债"):
            key = "debt_value"
        if row.get("label", "").startswith("股权市值"):
            key = "equity_value"
        result.append(
            {
                **row,
                "public_reference": refs.get(
                    key, gap("此字段暂无独立可靠公开解析器，保留模型值但不冒充实时来源")
                ),
                "model_basis_status": "原模型C/D列历史注释；非实时公开源，未经独立原文复核",
            }
        )
    return result


def stop():
    _stop.set()


def request_refresh():
    global _warming
    _stop.clear()
    with _lock:
        if _warming:
            return {"status": "already_running"}
        _warming = True

    def run():
        global _warming
        try:
            if _stop.is_set():
                return
            for model in workspace.list_models():
                if _stop.is_set():
                    return
                try:
                    from app.services.assumption_foundation import get_foundation

                    get_foundation(model["ticker"], False)
                except Exception:
                    pass
        finally:
            with _lock:
                _warming = False

    threading.Thread(target=run, name="public-assumption-startup-refresh", daemon=True).start()
    return {"status": "started", "cache_ttl_seconds": TTL, "model_writes": False}
