"""Parse only publicly visible forecast tables, never gated/embedded Pro data."""
import re
from datetime import datetime, timezone

from bs4 import BeautifulSoup

from app.services.management_briefing import fetch_public


def number(text):
    value = text.strip().replace(",", "").replace("$", "")
    match = re.fullmatch(r"([+-]?\d+(?:\.\d+)?)([TBMK%]?)", value)
    if not match:
        return None
    return float(match[1]) * {"": 1, "T": 1e12, "B": 1e9, "M": 1e6, "K": 1e3, "%": .01}[match[2]]


def parse(raw, url):
    soup = BeautifulSoup(raw, "html.parser")
    targets, revenue, earnings, financial = {}, {}, {}, {}
    for table in soup.select("table"):
        rows = [[cell.get_text(" ", strip=True) for cell in row.find_all(["th", "td"], recursive=False)] for row in table.select("tr")]
        if not rows or not rows[0]:
            continue
        header = rows[0]
        if header[0] == "Target":
            price = next((row for row in rows[1:] if row and row[0] == "Price"), [])
            for label, value in zip(header[1:], price[1:]):
                key = {"Low": "low", "Average": "mean", "Median": "median", "High": "high"}.get(label)
                if key and number(value) is not None:
                    targets[key] = number(value)
        elif header[0] in {"Revenue", "Revenue Growth", "EPS", "EPS Growth"}:
            collection = revenue if header[0].startswith("Revenue") else earnings
            for row in rows[1:]:
                if not row:
                    continue
                key = {"High": "high", "Low": "low", "Avg": "avg"}.get(row[0])
                if not key:
                    continue
                if "Growth" in header[0]:
                    if key != "avg":
                        continue
                    key = "growth"
                for period, value in zip(header[1:], row[1:]):
                    numeric = number(value)
                    if numeric is not None and re.fullmatch(r"20\d{2}", period):
                        collection.setdefault(period, {"period": period})[key] = numeric
        elif header[0] == "Fiscal Year":
            for row in rows[1:]:
                if not row:
                    continue
                for period, value in zip(header[1:], row[1:]):
                    financial.setdefault(period.replace("FY ", ""), {})[row[0]] = value
    conditions = []
    for period, values in revenue.items():
        details = financial.get(period, {})
        values["numberOfAnalysts"] = number(details.get("No. Analysts", ""))
        if period in earnings:
            earnings[period]["numberOfAnalysts"] = values["numberOfAnalysts"]
        conditions.append({"period": period, "period_end": details.get("Period Ending"),
                           "gross_margin": number(details.get("Gross Margin", "")),
                           "operating_income": number(details.get("Operating Income", "")),
                           "free_cash_flow": number(details.get("Free Cash Flow", ""))})
    date = re.search(r"Last updated:\s*([A-Za-z]{3} \d{1,2}, 20\d{2})", soup.get_text(" ", strip=True))
    return {"data_available": bool(targets or revenue or earnings), "targets": targets,
            "revenue": list(revenue.values()), "earnings": list(earnings.values()), "conditions": conditions,
            "source": "Stock Analysis / S&P Global / TipRanks", "source_url": url,
            "as_of": date[1] if date else None, "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "assumption_disclosure": "公开聚合预期；收入及现金流单位为美元，EPS/Forward P/E 为非 GAAP 调整口径。未公开的付费数据、各机构 WACC 和终值假设未提取。"}


def get_estimates(ticker):
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9.\-]{0,15}", ticker):
        raise ValueError("Invalid ticker")
    url = f"https://stockanalysis.com/stocks/{ticker.lower().replace('.', '-')}/forecast/"
    final, raw = fetch_public(url, {"stockanalysis.com"})
    return parse(raw, final)


def get_statistics(ticker):
    from app.services import cache
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9.\-]{0,15}", ticker):
        raise ValueError("Invalid ticker")
    def load():
        url = f"https://stockanalysis.com/stocks/{ticker.lower().replace('.', '-')}/statistics/"
        try:
            final, raw = fetch_public(url, {"stockanalysis.com"})
            soup = BeautifulSoup(raw, "html.parser")
            fields = {"Forward PE": "forward_pe", "PS Ratio": "ps_ratio", "EV / EBITDA": "ev_ebitda", "Enterprise Value": "ev", "Return on Equity (ROE)": "roe", "Return on Assets (ROA)": "roa", "Operating Margin": "operating_margin"}
            result = {}
            for row in soup.select("tr"):
                cells = row.find_all(["th", "td"], recursive=False)
                if len(cells) == 2:
                    field = fields.get(cells[0].get_text(" ", strip=True))
                    if field:
                        result[field] = number(cells[1].get_text(" ", strip=True))
            return {**result, "ratio_source_url": final, "ratio_retrieved_at": datetime.now(timezone.utc).isoformat(), "ratio_basis": "公开统计页；各比率期间见来源，不是同一时点实时重算"}
        except Exception:
            return {"ratio_error": "公开比率来源暂不可用"}
    return cache.get_or_set(f"workbook:public-statistics:{ticker}", 1800, load)
