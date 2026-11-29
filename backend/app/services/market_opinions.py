import re
from concurrent.futures import ThreadPoolExecutor

from app.services import cache, company_service, public_estimates, stock_news_service


def get_opinions(ticker):
    def load():
        with ThreadPoolExecutor(max_workers=2) as pool:
            forecast = pool.submit(company_service.get_estimates, ticker)
            news = stock_news_service.get_stock_news(ticker, days=30, limit=60)
            try:
                estimates = forecast.result()
            except Exception as exc:
                estimates = {"data_available": False, "error": type(exc).__name__}
        articles = [row for row in news.get("articles", []) if re.search(r"analyst|target price|price target|upgrade|downgrade|rating|分析师|目标价|评级|研报", row.get("title", ""), re.I)]
        if not estimates.get("data_available"):
            try:
                alternative = public_estimates.get_estimates(ticker)
                if alternative["data_available"]:
                    alternative["primary_source_error"] = estimates.get("error")
                    estimates = alternative
            except Exception as exc:
                estimates["fallback_error"] = str(exc)[:150]
        return {"ticker": ticker, "data_available": bool(estimates.get("data_available") or articles), "estimates": estimates, "articles": articles}
    return cache.get_or_set(f"workbook:opinions:v3:{ticker}", 3600, load)
