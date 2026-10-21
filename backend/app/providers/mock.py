"""Mock 数据源(演示模式)。

重要:mock 数据仅用于本地演示与测试,数据明确标记为
`is_mock=True`,绝不伪装成真实财务数据。生产环境应配置真实 Provider。
"""
from __future__ import annotations

from typing import Any, Dict, List

from app.providers.base import (
    CompanyProfileProvider,
    EstimateProvider,
    FinancialStatementProvider,
    MarketDataProvider,
    SourceMeta,
)

# 演示公司库:仅包含用于验证的样本。展示时标注为演示数据。
_DEMO_COMPANIES = {
    "NVDA": {
        "ticker": "NVDA",
        "name": "NVIDIA Corporation (DEMO DATA)",
        "exchange": "NASDAQ",
        "currency": "USD",
        "sector": "Technology",
        "industry": "Semiconductors",
        "country": "US",
        "website": "https://www.nvidia.com",
        "description": "演示数据:生产环境请配置真实数据源。",
    },
    "AMD": {
        "ticker": "AMD",
        "name": "Advanced Micro Devices, Inc. (DEMO DATA)",
        "exchange": "NASDAQ",
        "currency": "USD",
        "sector": "Technology",
        "industry": "Semiconductors",
        "country": "US",
        "website": "https://www.amd.com",
    },
    "AVGO": {
        "ticker": "AVGO",
        "name": "Broadcom Inc. (DEMO DATA)",
        "exchange": "NASDAQ",
        "currency": "USD",
        "sector": "Technology",
        "industry": "Semiconductors",
        "country": "US",
        "website": "https://www.broadcom.com",
    },
    "MU": {
        "ticker": "MU",
        "name": "Micron Technology, Inc. (DEMO DATA)",
        "exchange": "NASDAQ",
        "currency": "USD",
        "sector": "Technology",
        "industry": "Semiconductors",
        "country": "US",
        "website": "https://www.micron.com",
    },
    "TSM": {
        "ticker": "TSM",
        "name": "Taiwan Semiconductor Manufacturing (DEMO DATA)",
        "exchange": "NYSE",
        "currency": "USD",
        "sector": "Technology",
        "industry": "Semiconductors",
        "country": "TW",
        "website": "https://www.tsmc.com",
    },
}

# 这些字段不参与金额换算(期间/财年/是否实际/每股指标)
_NON_MONETARY_KEYS = {"period", "fiscal_year", "is_actual", "eps"}


def _to_yi_usd(data: Dict[str, List[Dict[str, Any]]]) -> Dict[str, List[Dict[str, Any]]]:
    """将金额由百万美元(USD millions)换算为亿美元(USD 100M)用于展示。

    仅对数值型金额字段换算,期间/财年/每股(EPS)等保持不变。
    """
    out: Dict[str, List[Dict[str, Any]]] = {}
    for stmt, rows in data.items():
        new_rows = []
        for row in rows:
            nr = dict(row)
            for k, v in nr.items():
                if k not in _NON_MONETARY_KEYS and isinstance(v, (int, float)):
                    nr[k] = v / 100.0
            new_rows.append(nr)
        out[stmt] = new_rows
    return out


# 演示财务数据(多 ticker,标注 is_mock)
_DEMO_FINANCIALS: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
    "NVDA": {
        "income": [
            {"period": "FY2024", "fiscal_year": 2024, "revenue": 60922.0, "gross_profit": 42744.0,
             "operating_income": 32972.0, "ebit": 32972.0, "ebitda": 36715.0, "net_income": 29760.0,
             "eps": 11.93, "da": 3743.0, "rd": 8734.0, "sga": 7650.0},
            {"period": "FY2025", "fiscal_year": 2025, "revenue": 130497.0, "gross_profit": 93965.0,
             "operating_income": 81344.0, "ebit": 81344.0, "ebitda": 86822.0, "net_income": 72880.0,
             "eps": 29.32, "da": 5478.0, "rd": 12948.0, "sga": 12686.0},
            {"period": "FY2026E", "fiscal_year": 2026, "revenue": 193000.0, "gross_profit": 142000.0,
             "operating_income": 124000.0, "ebit": 124000.0, "ebitda": 132000.0, "net_income": 112000.0,
             "eps": 45.0, "da": 8000.0, "rd": 17000.0, "sga": 18000.0, "is_actual": False},
        ],
        "balance": [
            {"period": "FY2024", "fiscal_year": 2024, "cash": 13000.0, "short_term_investments": 22000.0,
             "total_debt": 9500.0, "current_debt": 1000.0, "long_term_debt": 8500.0,
             "total_assets": 110000.0, "total_equity": 78000.0, "minority_interest": 0.0},
            {"period": "FY2025", "fiscal_year": 2025, "cash": 14300.0, "short_term_investments": 23000.0,
             "total_debt": 10900.0, "current_debt": 1200.0, "long_term_debt": 9700.0,
             "total_assets": 135000.0, "total_equity": 95000.0, "minority_interest": 0.0},
            {"period": "FY2026E", "fiscal_year": 2026, "cash": 16000.0, "short_term_investments": 25000.0,
             "total_debt": 12000.0, "current_debt": 1500.0, "long_term_debt": 10500.0,
             "total_assets": 160000.0, "total_equity": 112000.0, "minority_interest": 0.0, "is_actual": False},
        ],
        "cashflow": [
            {"period": "FY2024", "fiscal_year": 2024, "operating_cash_flow": 48000.0, "capex": 3000.0,
             "free_cash_flow": 45000.0, "da": 3700.0, "change_in_nwc": 2500.0},
            {"period": "FY2025", "fiscal_year": 2025, "operating_cash_flow": 71200.0, "capex": 5000.0,
             "free_cash_flow": 66200.0, "da": 5478.0, "change_in_nwc": 3400.0},
            {"period": "FY2026E", "fiscal_year": 2026, "operating_cash_flow": 95000.0, "capex": 6000.0,
             "free_cash_flow": 89000.0, "da": 6500.0, "change_in_nwc": 4000.0, "is_actual": False},
        ],
    },
    "AMD": {
        "income": [
            {"period": "FY2024", "fiscal_year": 2024, "revenue": 25785.0, "gross_profit": 12266.0,
             "operating_income": 2095.0, "ebit": 2095.0, "ebitda": 4698.0, "net_income": 1954.0,
             "eps": 1.21, "da": 2603.0, "rd": 5916.0, "sga": 4255.0},
            {"period": "FY2025", "fiscal_year": 2025, "revenue": 25102.0, "gross_profit": 10680.0,
             "operating_income": 577.0, "ebit": 577.0, "ebitda": 3544.0, "net_income": -482.0,
             "eps": -0.30, "da": 2967.0, "rd": 5862.0, "sga": 4241.0},
            {"period": "FY2026E", "fiscal_year": 2026, "revenue": 28000.0, "gross_profit": 12800.0,
             "operating_income": 2500.0, "ebit": 2500.0, "ebitda": 5600.0, "net_income": 2200.0,
             "eps": 1.35, "da": 3100.0, "rd": 6200.0, "sga": 4100.0, "is_actual": False},
        ],
        "balance": [
            {"period": "FY2024", "fiscal_year": 2024, "cash": 5800.0, "short_term_investments": 0.0,
             "total_debt": 2800.0, "current_debt": 0.0, "long_term_debt": 2800.0,
             "total_assets": 62000.0, "total_equity": 51000.0, "minority_interest": 0.0},
            {"period": "FY2025", "fiscal_year": 2025, "cash": 6797.0, "short_term_investments": 0.0,
             "total_debt": 3121.0, "current_debt": 0.0, "long_term_debt": 3121.0,
             "total_assets": 69653.0, "total_equity": 56241.0, "minority_interest": 0.0},
            {"period": "FY2026E", "fiscal_year": 2026, "cash": 7500.0, "short_term_investments": 0.0,
             "total_debt": 3500.0, "current_debt": 0.0, "long_term_debt": 3500.0,
             "total_assets": 76000.0, "total_equity": 62000.0, "minority_interest": 0.0, "is_actual": False},
        ],
        "cashflow": [
            {"period": "FY2024", "fiscal_year": 2024, "operating_cash_flow": 2800.0, "capex": 1100.0,
             "free_cash_flow": 1700.0, "da": 2400.0, "change_in_nwc": -300.0},
            {"period": "FY2025", "fiscal_year": 2025, "operating_cash_flow": 3655.0, "capex": 1309.0,
             "free_cash_flow": 2346.0, "da": 2967.0, "change_in_nwc": -411.0},
            {"period": "FY2026E", "fiscal_year": 2026, "operating_cash_flow": 4500.0, "capex": 1500.0,
             "free_cash_flow": 3000.0, "da": 3200.0, "change_in_nwc": 300.0, "is_actual": False},
        ],
    },
    "AVGO": {
        "income": [
            {"period": "FY2024", "fiscal_year": 2024, "revenue": 51657.0, "gross_profit": 39241.0,
             "operating_income": 23624.0, "ebit": 23624.0, "ebitda": 30933.0, "net_income": 18963.0,
             "eps": 39.55, "da": 7309.0, "rd": 5175.0, "sga": 10442.0},
            {"period": "FY2025", "fiscal_year": 2025, "revenue": 59020.0, "gross_profit": 43802.0,
             "operating_income": 24208.0, "ebit": 24208.0, "ebitda": 32573.0, "net_income": 173.0,
             "eps": 0.36, "da": 8365.0, "rd": 6025.0, "sga": 13569.0},
            {"period": "FY2026E", "fiscal_year": 2026, "revenue": 64000.0, "gross_profit": 48000.0,
             "operating_income": 28000.0, "ebit": 28000.0, "ebitda": 37000.0, "net_income": 21000.0,
             "eps": 43.8, "da": 9000.0, "rd": 6500.0, "sga": 13500.0, "is_actual": False},
        ],
        "balance": [
            {"period": "FY2024", "fiscal_year": 2024, "cash": 9200.0, "short_term_investments": 0.0,
             "total_debt": 59000.0, "current_debt": 1600.0, "long_term_debt": 57400.0,
             "total_assets": 150000.0, "total_equity": 40000.0, "minority_interest": 0.0},
            {"period": "FY2025", "fiscal_year": 2025, "cash": 9870.0, "short_term_investments": 0.0,
             "total_debt": 61680.0, "current_debt": 1748.0, "long_term_debt": 59932.0,
             "total_assets": 165321.0, "total_equity": 43972.0, "minority_interest": 0.0},
            {"period": "FY2026E", "fiscal_year": 2026, "cash": 11000.0, "short_term_investments": 0.0,
             "total_debt": 64000.0, "current_debt": 1900.0, "long_term_debt": 62100.0,
             "total_assets": 180000.0, "total_equity": 48000.0, "minority_interest": 0.0, "is_actual": False},
        ],
        "cashflow": [
            {"period": "FY2024", "fiscal_year": 2024, "operating_cash_flow": 17000.0, "capex": 400.0,
             "free_cash_flow": 16600.0, "da": 7000.0, "change_in_nwc": 500.0},
            {"period": "FY2025", "fiscal_year": 2025, "operating_cash_flow": 20458.0, "capex": 458.0,
             "free_cash_flow": 20000.0, "da": 8365.0, "change_in_nwc": 650.0},
            {"period": "FY2026E", "fiscal_year": 2026, "operating_cash_flow": 23000.0, "capex": 500.0,
             "free_cash_flow": 22500.0, "da": 9000.0, "change_in_nwc": 700.0, "is_actual": False},
        ],
    },
    "MU": {
        "income": [
            {"period": "FY2024", "fiscal_year": 2024, "revenue": 17604.0, "gross_profit": 3161.0,
             "operating_income": -1360.0, "ebit": -1360.0, "ebitda": 2165.0, "net_income": -1496.0,
             "eps": -1.36, "da": 3525.0, "rd": 2767.0, "sga": 954.0},
            {"period": "FY2025", "fiscal_year": 2025, "revenue": 25043.0, "gross_profit": 7295.0,
             "operating_income": 2106.0, "ebit": 2106.0, "ebitda": 6604.0, "net_income": 1896.0,
             "eps": 1.69, "da": 4498.0, "rd": 3201.0, "sga": 1198.0},
            {"period": "FY2026E", "fiscal_year": 2026, "revenue": 32000.0, "gross_profit": 11000.0,
             "operating_income": 4500.0, "ebit": 4500.0, "ebitda": 9500.0, "net_income": 3500.0,
             "eps": 3.12, "da": 5000.0, "rd": 3400.0, "sga": 1100.0, "is_actual": False},
        ],
        "balance": [
            {"period": "FY2024", "fiscal_year": 2024, "cash": 8200.0, "short_term_investments": 1500.0,
             "total_debt": 7800.0, "current_debt": 550.0, "long_term_debt": 7250.0,
             "total_assets": 49000.0, "total_equity": 34000.0, "minority_interest": 0.0},
            {"period": "FY2025", "fiscal_year": 2025, "cash": 9860.0, "short_term_investments": 1715.0,
             "total_debt": 9264.0, "current_debt": 631.0, "long_term_debt": 8633.0,
             "total_assets": 55830.0, "total_equity": 39628.0, "minority_interest": 0.0},
            {"period": "FY2026E", "fiscal_year": 2026, "cash": 11000.0, "short_term_investments": 2000.0,
             "total_debt": 10000.0, "current_debt": 700.0, "long_term_debt": 9300.0,
             "total_assets": 62000.0, "total_equity": 44000.0, "minority_interest": 0.0, "is_actual": False},
        ],
        "cashflow": [
            {"period": "FY2024", "fiscal_year": 2024, "operating_cash_flow": 6500.0, "capex": 3500.0,
             "free_cash_flow": 3000.0, "da": 3500.0, "change_in_nwc": -300.0},
            {"period": "FY2025", "fiscal_year": 2025, "operating_cash_flow": 8722.0, "capex": 4495.0,
             "free_cash_flow": 4227.0, "da": 4498.0, "change_in_nwc": -471.0},
            {"period": "FY2026E", "fiscal_year": 2026, "operating_cash_flow": 11000.0, "capex": 5500.0,
             "free_cash_flow": 5500.0, "da": 5000.0, "change_in_nwc": -500.0, "is_actual": False},
        ],
    },
    "TSM": {
        "income": [
            {"period": "FY2024", "fiscal_year": 2024, "revenue": 90055.0, "gross_profit": 46047.0,
             "operating_income": 38936.0, "ebit": 38936.0, "ebitda": 64757.0, "net_income": 36190.0,
             "eps": 6.99, "da": 25821.0, "rd": 5650.0, "sga": 1461.0},
            {"period": "FY2025", "fiscal_year": 2025, "revenue": 105000.0, "gross_profit": 53500.0,
             "operating_income": 45500.0, "ebit": 45500.0, "ebitda": 74500.0, "net_income": 39000.0,
             "eps": 7.53, "da": 29000.0, "rd": 6500.0, "sga": 1500.0},
            {"period": "FY2026E", "fiscal_year": 2026, "revenue": 118000.0, "gross_profit": 61000.0,
             "operating_income": 52000.0, "ebit": 52000.0, "ebitda": 83000.0, "net_income": 44000.0,
             "eps": 8.50, "da": 31000.0, "rd": 7200.0, "sga": 1800.0, "is_actual": False},
        ],
        "balance": [
            {"period": "FY2024", "fiscal_year": 2024, "cash": 27000.0, "short_term_investments": 4500.0,
             "total_debt": 20000.0, "current_debt": 2800.0, "long_term_debt": 17200.0,
             "total_assets": 175000.0, "total_equity": 128000.0, "minority_interest": 0.0},
            {"period": "FY2025", "fiscal_year": 2025, "cash": 30000.0, "short_term_investments": 5000.0,
             "total_debt": 22000.0, "current_debt": 3000.0, "long_term_debt": 19000.0,
             "total_assets": 198000.0, "total_equity": 143000.0, "minority_interest": 0.0},
            {"period": "FY2026E", "fiscal_year": 2026, "cash": 33000.0, "short_term_investments": 5500.0,
             "total_debt": 24000.0, "current_debt": 3300.0, "long_term_debt": 20700.0,
             "total_assets": 220000.0, "total_equity": 158000.0, "minority_interest": 0.0, "is_actual": False},
        ],
        "cashflow": [
            {"period": "FY2024", "fiscal_year": 2024, "operating_cash_flow": 52000.0, "capex": 30000.0,
             "free_cash_flow": 22000.0, "da": 26000.0, "change_in_nwc": -1500.0},
            {"period": "FY2025", "fiscal_year": 2025, "operating_cash_flow": 60000.0, "capex": 38000.0,
             "free_cash_flow": 22000.0, "da": 29000.0, "change_in_nwc": -2000.0},
            {"period": "FY2026E", "fiscal_year": 2026, "operating_cash_flow": 68000.0, "capex": 42000.0,
             "free_cash_flow": 26000.0, "da": 31000.0, "change_in_nwc": -2200.0, "is_actual": False},
        ],
    },
}


class MockProfileProvider(CompanyProfileProvider):
    name = "mock"

    def get_profile(self, ticker: str) -> Dict[str, Any]:
        t = ticker.upper()
        if t not in _DEMO_COMPANIES:
            raise Exception("Company not found in demo data")
        data = dict(_DEMO_COMPANIES[t])
        data["is_mock"] = True
        return data

    def search(self, query: str) -> List[Dict[str, Any]]:
        q = query.upper()
        results = []
        for t, c in _DEMO_COMPANIES.items():
            if q in t or q in c["name"].upper():
                item = dict(c)
                item["is_mock"] = True
                results.append(item)
        return results

    def normalize_ticker(self, ticker: str) -> str:
        return ticker.upper()


class MockFinancialProvider(FinancialStatementProvider):
    name = "mock"

    def get_financials(self, ticker: str, years: int = 10) -> Dict[str, Any]:
        t = ticker.upper()
        data = _DEMO_FINANCIALS.get(t)
        if data is None:
            raise Exception(f"Demo financials not available for {t}")
        data = _to_yi_usd(data)  # 金额由百万美元换算为亿美元展示
        return {"data": data, "source": self._source_meta()}

    def _source_meta(self) -> Dict[str, Any]:
        return SourceMeta(
            provider="mock",
            source_type="financial",
            currency="USD",
            unit="亿美元",
            is_actual=True,
            raw_meta={"is_mock": True, "warning": "演示数据,非真实财务数据"},
        ).__dict__


class MockMarketProvider(MarketDataProvider):
    name = "mock"

    def get_price(self, ticker: str) -> Dict[str, Any]:
        prices = {"NVDA": 165.0, "AMD": 180.0, "AVGO": 220.0, "MU": 125.0, "TSM": 185.0}
        t = ticker.upper()
        if t not in prices:
            raise Exception("Price not available for demo ticker")
        return {
            "price": prices[t],
            "currency": "USD",
            "is_mock": True,
            "source": SourceMeta(provider="mock", source_type="price", currency="USD").__dict__,
        }

    def get_market_snapshot(self, ticker: str) -> Dict[str, Any]:
        snapshots = {
            "NVDA": {"price": 165.0, "change_percent": -1.24, "market_cap": 4050000.0, "ev": 4040000.0, "pe_ratio": 42.0,
                     "forward_pe": 36.0, "ev_ebitda": 46.0, "ps_ratio": 31.0, "ev_sales": 30.5,
                     "fcf_yield": 0.016, "beta": 1.67, "shares_outstanding": 24500.0},
            "AMD": {"price": 180.0, "change_percent": 0.86, "market_cap": 290000.0, "ev": 295000.0, "pe_ratio": 55.0,
                    "forward_pe": 40.0, "ev_ebitda": 40.0, "ps_ratio": 12.0, "ev_sales": 11.5,
                    "fcf_yield": 0.012, "beta": 1.6, "shares_outstanding": 1620.0},
            "AVGO": {"price": 220.0, "change_percent": 1.42, "market_cap": 1030000.0, "ev": 1020000.0, "pe_ratio": 38.0,
                     "forward_pe": 33.0, "ev_ebitda": 35.0, "ps_ratio": 18.0, "ev_sales": 17.5,
                     "fcf_yield": 0.020, "beta": 1.4, "shares_outstanding": 4700.0},
            "MU": {"price": 125.0, "change_percent": -2.10, "market_cap": 138000.0, "ev": 140000.0, "pe_ratio": 22.0,
                   "forward_pe": 18.0, "ev_ebitda": 14.0, "ps_ratio": 5.5, "ev_sales": 5.2,
                   "fcf_yield": 0.035, "beta": 1.8, "shares_outstanding": 1100.0},
            "TSM": {"price": 185.0, "change_percent": 0.55, "market_cap": 960000.0, "ev": 950000.0, "pe_ratio": 28.0,
                    "forward_pe": 25.0, "ev_ebitda": 18.0, "ps_ratio": 13.0, "ev_sales": 12.5,
                    "fcf_yield": 0.018, "beta": 1.1, "shares_outstanding": 5200.0},
        }
        t = ticker.upper()
        if t not in snapshots:
            return {
                "price": self.get_price(t)["price"],
                "change_percent": 0.0,
                "market_cap": None, "ev": None, "pe_ratio": None, "forward_pe": None,
                "ev_ebitda": None, "ps_ratio": None, "ev_sales": None, "fcf_yield": None,
                "beta": None, "shares_outstanding": None,
                "is_mock": True,
            }
        s = dict(snapshots[t])
        s["is_mock"] = True
        s["source"] = SourceMeta(provider="mock", source_type="market", currency="USD").__dict__
        return s


class MockEstimateProvider(EstimateProvider):
    name = "mock"

    def get_estimates(self, ticker: str) -> Dict[str, Any]:
        estimates = {
            "NVDA": {
                "revenue_growth_2027E": 0.30, "revenue_growth_2028E": 0.25,
                "ebit_margin": 0.60, "eps_2027E": 60.0, "n_analysts": 60,
                "is_mock": True,
            }
        }
        return estimates.get(ticker.upper(), {"is_mock": True, "available": False})
