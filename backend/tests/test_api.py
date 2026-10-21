"""API 集成测试(使用 FastAPI TestClient)。"""
from __future__ import annotations

import pytest

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_root():
    r = client.get("/")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_company_search():
    r = client.get("/api/company/search", params={"q": "NVDA"})
    assert r.status_code == 200
    assert isinstance(r.json(), list)


def test_company_profile():
    r = client.get("/api/company/NVDA")
    assert r.status_code == 200
    data = r.json()
    assert data["ticker"] == "NVDA"


def test_market_data():
    r = client.get("/api/company/NVDA/market")
    assert r.status_code == 200
    data = r.json()
    assert "price" in data


def test_financials():
    r = client.get("/api/company/NVDA/financials")
    assert r.status_code == 200
    data = r.json()
    assert isinstance(data, list)
    assert len(data) > 0


def test_dcf_calculate():
    payload = {
        "ticker": "NVDA",
        "base_revenue": 1000.0,
        "base_ebit": 200.0,
        "base_da": 50.0,
        "base_capex": 70.0,
        "base_nwc_change": 30.0,
        "forecast_years": 5,
        "discount_convention": "year_end",
        "assumptions": [
            {"key": "revenue_cagr", "value": 0.10, "source": "user"},
            {"key": "ebit_margin", "value": 0.20, "source": "user"},
            {"key": "wacc", "value": 0.09, "source": "user"},
            {"key": "terminal_growth", "value": 0.03, "source": "user"},
            {"key": "tax_rate", "value": 0.20, "source": "user"},
            {"key": "cash", "value": 300.0, "source": "user"},
            {"key": "debt", "value": 200.0, "source": "user"},
            {"key": "diluted_shares", "value": 100.0, "source": "user"},
        ],
        "prob_bear": 0.2,
        "prob_base": 0.6,
        "prob_bull": 0.2,
    }
    r = client.post("/api/dcf/calculate", json=payload)
    assert r.status_code == 200
    data = r.json()
    assert data["base"] is not None
    assert data["base"]["intrinsic_per_share"] == pytest.approx(30.45, rel=2e-2)
    assert data["bull"]["intrinsic_per_share"] > data["bear"]["intrinsic_per_share"]
    assert data["probability_weighted_intrinsic"] is not None
    assert data["bridge"] is not None


def test_dcf_sensitivity():
    payload = {
        "x_axis": "wacc",
        "x_range": [0.07, 0.08, 0.09],
        "y_axis": "terminal_growth",
        "y_range": [0.02, 0.03],
        "assumptions": [
            {"key": "base_revenue", "value": 1000.0},
            {"key": "base_ebit", "value": 200.0},
            {"key": "base_da", "value": 50.0},
            {"key": "base_capex", "value": 70.0},
            {"key": "base_nwc_change", "value": 30.0},
            {"key": "ebit_margin", "value": 0.20},
            {"key": "tax_rate", "value": 0.20},
            {"key": "cash", "value": 300.0},
            {"key": "debt", "value": 200.0},
            {"key": "diluted_shares", "value": 100.0},
        ],
    }
    r = client.post("/api/dcf/sensitivity", json=payload)
    assert r.status_code == 200
    data = r.json()
    assert len(data["grid"]) == 2
    assert len(data["grid"][0]) == 3


def test_x_unconfigured():
    r = client.get("/api/company/NVDA/x")
    assert r.status_code == 200
    assert r.json()["configured"] is False


def test_export():
    r = client.post("/api/export/excel", json={"ticker": "NVDA", "scenario": "base"})
    assert r.status_code == 200
    assert "file_id" in r.json()
