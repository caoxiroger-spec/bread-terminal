from concurrent.futures import ThreadPoolExecutor
from statistics import median
from app.services import company_service, cache
from app.services import public_estimates, workbook_workspace as workspace
from sqlalchemy import Table, Column, String, JSON, select, insert, update, delete

selections = Table("workbook_peer_groups", workspace.metadata, Column("ticker", String(24), primary_key=True), Column("peers", JSON))

GROUPS = [
    ("半导体设计与 AI 算力", ["NVDA", "AMD", "AVGO", "MRVL", "ARM", "QCOM"]),
    ("半导体制造与存储", ["TSM", "MU", "INTC", "GFS", "UMC"]),
    ("平台与云计算", ["MSFT", "GOOG", "AMZN", "META", "ORCL"]),
    ("消费电子", ["AAPL", "DELL", "HPQ", "SONY"]),
    ("汽车与新能源", ["TSLA", "GM", "F", "TM", "RIVN"]),
    ("电商平台", ["PDD", "BABA", "JD", "AMZN", "MELI"]),
    ("特种材料与连接", ["GLW", "TEL", "APH", "MMM"]),
    ("多元化控股与保险", ["BRK.B", "BAM", "BN", "CB", "MKL"]),
]


def selection(ticker):
    workspace._tables()
    with workspace.engine.connect() as connection:
        return connection.execute(select(selections.c.peers).where(selections.c.ticker == ticker)).scalar()


def save_selection(ticker, peers):
    ticker = workspace.canonical(ticker)
    peers = list(dict.fromkeys(workspace.canonical(peer) for peer in peers if peer.strip()))
    peers = [peer for peer in peers if peer != ticker]
    if len(peers) > 20:
        raise ValueError("最多设置 20 家可比公司")
    old = selection(ticker)
    with workspace.engine.begin() as connection:
        if not peers:
            connection.execute(delete(selections).where(selections.c.ticker == ticker))
        elif old is None:
            connection.execute(insert(selections).values(ticker=ticker, peers=peers))
        else:
            connection.execute(update(selections).where(selections.c.ticker == ticker).values(peers=peers))
    cache.delete(f"workbook:comparables:v2:{ticker}")
    return {"ticker": ticker, "peers": peers}


def get_comparables(ticker):
    ticker = ticker.upper()
    group, peers = next(((group, peers) for group, peers in GROUPS if ticker in peers), ("待设置可比公司", [ticker]))
    custom = selection(ticker)
    if custom:
        group, peers = "自选可比公司", [ticker, *custom]
    def load(symbol):
        try:
            market = company_service.get_market(symbol)
            if market.get("is_demo") or not market.get("data_available"):
                return {"ticker": symbol, "error": "真实行情不可用"}
            statistics = public_estimates.get_statistics(symbol)
            enriched = {**market}
            for key, value in statistics.items():
                if enriched.get(key) is None:
                    enriched[key] = value
            return {"ticker": symbol, **enriched}
        except Exception as exc:
            return {"ticker": symbol, "error": str(exc)}
    def fetch():
        with ThreadPoolExecutor(max_workers=4) as executor:
            rows = list(executor.map(load, peers))
        multiples = [r["pe_ratio"] for r in rows if r["ticker"] != ticker and isinstance(r.get("pe_ratio"), (int, float)) and r["pe_ratio"] > 0]
        return {"ticker": ticker, "data_available": any(row.get("price") is not None for row in rows), "group": group, "selection_basis": "行业参考组；商业模式、地域和规模差异需单独判断", "rows": rows,
                "median_pe": median(multiples) if multiples else None, "median_pe_sample": len(multiples)}
    return cache.get_or_set(f"workbook:comparables:v2:{ticker}", 60, fetch)
