"""Free SEC company facts, with explicit period/unit/accession provenance."""
from datetime import date, datetime, timezone

import httpx

from app.config import settings
from app.services import cache
from app.services.management_discussion_service import _SEC_CIK

TAGS = {
    "营业收入": ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet"],
    "营业成本": ["CostOfRevenue", "CostOfGoodsAndServicesSold"],
    "毛利润": ["GrossProfit"], "营业利润": ["OperatingIncomeLoss"],
    "净利润": ["NetIncomeLoss", "ProfitLoss"], "研发费用": ["ResearchAndDevelopmentExpense"],
    "所得税": ["IncomeTaxExpenseBenefit"], "基本EPS": ["EarningsPerShareBasic"],
    "资产总计": ["Assets"], "负债合计": ["Liabilities"],
    "股东权益合计": ["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    "货币资金": ["CashAndCashEquivalentsAtCarryingValue"], "存货": ["InventoryNet"],
    "流动资产合计": ["AssetsCurrent"], "流动负债合计": ["LiabilitiesCurrent"],
    "应收账款": ["AccountsReceivableNetCurrent"], "应付账款": ["AccountsPayableCurrent"],
    "资本支出": ["PaymentsToAcquirePropertyPlantAndEquipment"],
    "经营活动现金流 (OCF)": ["NetCashProvidedByUsedInOperatingActivities"],
    "销售管理费用": ["SellingGeneralAndAdministrativeExpense"],
    "折旧与摊销": ["DepreciationDepletionAndAmortization"],
    "固定资产净值": ["PropertyPlantAndEquipmentNet"],
    "商誉": ["Goodwill"], "无形资产净值": ["FiniteLivedIntangibleAssetsNet"],
    "短期投资": ["ShortTermInvestments"],
}
IFRS_TAGS = {
    "营业收入": ["Revenue"], "营业成本": ["CostOfSales"], "毛利润": ["GrossProfit"],
    "营业利润": ["ProfitLossFromOperatingActivities"], "净利润": ["ProfitLoss"],
    "研发费用": ["ResearchAndDevelopmentExpense"], "所得税": ["IncomeTaxExpenseContinuingOperations"],
    "基本EPS": ["BasicEarningsLossPerShare"], "资产总计": ["Assets"], "负债合计": ["Liabilities"],
    "股东权益合计": ["EquityAttributableToOwnersOfParent", "Equity"], "货币资金": ["CashAndCashEquivalents"],
    "存货": ["Inventories"], "流动资产合计": ["CurrentAssets"], "流动负债合计": ["CurrentLiabilities"],
    "应收账款": ["CurrentTradeReceivables"], "应付账款": ["TradeAndOtherCurrentPayables"],
    "资本支出": ["PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities"],
    "经营活动现金流 (OCF)": ["CashFlowsFromUsedInOperatingActivities"],
    "固定资产净值": ["PropertyPlantAndEquipment"], "商誉": ["Goodwill"],
    "无形资产净值": ["IntangibleAssetsOtherThanGoodwill"],
}


def resolve_cik(ticker):
    if ticker in _SEC_CIK:
        return _SEC_CIK[ticker]
    def fetch():
        try:
            response = httpx.get("https://www.sec.gov/files/company_tickers.json", headers={"User-Agent": settings.sec_user_agent}, timeout=8)
            response.raise_for_status()
            return {str(row["ticker"]).replace("-", "."): str(row["cik_str"]).zfill(10) for row in response.json().values()}
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            return {}
    return cache.get_or_set("workbook:sec-tickers", 86400, fetch).get(ticker)


def parse_facts(body, cik):
    standard = "us-gaap" if body.get("facts", {}).get("us-gaap") else "ifrs-full"
    facts = body.get("facts", {}).get(standard, {})
    tag_mapping = TAGS if standard == "us-gaap" else IFRS_TAGS
    rows = []
    for label, tags in tag_mapping.items():
        candidates = []
        for priority, tag in enumerate(tags):
            for unit, entries in facts.get(tag, {}).get("units", {}).items():
                for item in entries:
                    if item.get("form") not in {"10-K", "10-K/A", "10-Q", "10-Q/A", "20-F", "20-F/A", "6-K", "6-K/A", "8-K", "8-K/A"} or not isinstance(item.get("val"), (int, float)):
                        continue
                    try:
                        end = date.fromisoformat(item["end"])
                        if end > date.today() or end.year < date.today().year - 6:
                            continue
                        duration = (end - date.fromisoformat(item["start"])).days if item.get("start") else None
                        period_type = "annual" if duration is not None and 300 <= duration <= 400 else "quarter" if duration is not None and 70 <= duration <= 110 else "instant" if duration is None else "year_to_date"
                        accession = item["accn"]
                        candidates.append({"metric": label, "tag": tag, "value": item["val"], "unit": unit,
                                           "start": item.get("start"), "end": item["end"], "filed": item.get("filed"),
                                           "period_type": period_type, "form": item["form"], "accession": accession,
                                           "url": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}/{accession}-index.html",
                                           "priority": priority, "accounting_standard": standard})
                    except (KeyError, TypeError, ValueError):
                        continue
        selected = {}
        for item in sorted(candidates, key=lambda row: (row["filed"] or "", -row["priority"]), reverse=True):
            key = (item["start"], item["end"], item["unit"])
            if key not in selected:
                selected[key] = item
        rows.extend(selected.values())
    rows.sort(key=lambda row: (row["end"], row["filed"] or "", row["metric"]), reverse=True)
    return rows


def get_facts(ticker, refresh=False):
    ticker = ticker.upper()
    cik = resolve_cik(ticker)
    if not cik:
        return {"ticker": ticker, "data_available": False, "rows": [], "error": "此股票尚未配置 SEC CIK，未用其他公司的数据替代"}
    key = f"workbook:sec-facts:v6:{ticker}:{cik}"
    if refresh:
        cache.delete(key)
    def fetch():
        url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
        try:
            response = httpx.get(url, headers={"User-Agent": settings.sec_user_agent, "Accept-Encoding": "gzip, deflate"}, timeout=httpx.Timeout(15, connect=5))
            response.raise_for_status()
            body = response.json()
            if int(body.get("cik", -1)) != int(cik):
                raise ValueError("SEC 返回公司身份不一致，已拒绝载入")
            rows = parse_facts(body, cik)
            latest = max((row["end"] for row in rows), default="1900-01-01")
            supplement_errors = []
            if (date.today() - date.fromisoformat(latest)).days > 100:
                from app.services.inline_filing_facts import latest_inline_facts
                try:
                    additions = latest_inline_facts(cik)
                except Exception as exc:
                    additions = []
                    supplement_errors.append("原始财报读取失败: " + type(exc).__name__)
                combined = {(row["metric"], row["start"], row["end"], row["unit"]): row for row in rows}
                for row in additions:
                    identity = (row["metric"], row["start"], row["end"], row["unit"])
                    previous = combined.get(identity)
                    if previous is None or (row["filed"] or "") >= (previous["filed"] or ""):
                        combined[identity] = row
                rows = list(combined.values())
                latest = max((row["end"] for row in rows), default="1900-01-01")
            if (date.today() - date.fromisoformat(latest)).days > 100:
                from app.services.management_briefing import sec_briefings
                articles, _ = sec_briefings(ticker)
                existing = {(row["metric"], row["end"], row["unit"], row["period_type"]) for row in rows}
                for article in articles:
                    for fact in article.get("disclosed_facts", []):
                        identity = (fact["metric"], fact["end"], fact["unit"], fact["period_type"])
                        if identity not in existing:
                            rows.append(fact)
                            existing.add(identity)
            rows.sort(key=lambda row: (row["end"], row["filed"] or "", row["metric"]), reverse=True)
            return {"ticker": ticker, "data_available": bool(rows), "rows": rows,
                    "retrieved_at": datetime.now(timezone.utc).isoformat(), "source": "SEC EDGAR 汇总与原始披露", "source_url": url,
                    "supplement_errors": supplement_errors,
                    "error": None if rows else "未找到可映射的 US-GAAP/IFRS 标准标签，可能需要公司自定义标签"}
        except Exception as exc:
            return {"ticker": ticker, "data_available": False, "rows": [], "source_url": url, "error": f"SEC 数据暂不可用: {type(exc).__name__}"}
    existing = cache.get(key)
    if existing is not None:
        return existing
    result = fetch()
    cache.set(key, result, 900 if result["data_available"] else 60)
    return result
