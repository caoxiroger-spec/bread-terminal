"""pytest 全局配置。

测试环境统一使用:
- 演示数据源(Mock provider,不依赖网络/API Key/yfinance)
- SQLite 数据库(无需本地 PostgreSQL)
"""
from __future__ import annotations

import os

# 必须在 import app.* 之前设置环境变量
os.environ.setdefault("YAHOO_ENABLED", "false")
os.environ.setdefault("LLM_PROVIDER", "mock")
os.environ.setdefault("X_ENABLED", "false")
# 测试环境固定使用 Mock provider(演示数据,不依赖外部网络/API Key)。
# 生产环境(exe)不设置此变量,get_x_provider() 默认 auto 走真实社交聚合。
os.environ.setdefault("X_PROVIDER", "mock")
os.environ.setdefault("SEED_DEMO_DATA", "false")
os.environ.setdefault("DATABASE_URL", "sqlite:///./dcf_test.db")
os.environ.setdefault("REDIS_CACHE_URL", "redis://localhost:6379/1")
os.environ.setdefault("CELERY_BROKER_URL", "redis://localhost:6379/2")
# 测试不写磁盘缓存(backend/.cache),避免用例之间互相污染。
# 生产环境(exe)默认启用磁盘缓存,重启后关键数据仍可秒开。
os.environ.setdefault("DCF_CACHE_DISK", "0")
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("MARKET_DATA_PROVIDER", "mock")
os.environ.setdefault("PRICE_HISTORY_PROVIDER", "mock")
os.environ.setdefault("STARTUP_BACKGROUND_REFRESH", "false")


import pytest


@pytest.fixture
def real_workbooks():
    """需要真实原始模型目录(EXCEL_MODEL_ROOT)的用例;目录缺失时跳过而不是报错。"""
    from app.config import settings
    from app.services import excel_model_service as excel

    root = settings.excel_model_dir()
    if excel._workbook_path("NVDA") is None:
        pytest.skip(f"需要原始 Excel 模型目录(EXCEL_MODEL_ROOT),当前 {root} 下没有 NVDA 模型")
    return root


@pytest.fixture
def workbook_models(tmp_path, monkeypatch):
    from openpyxl import Workbook
    from app.config import settings
    from app.services import excel_model_service as excel

    monkeypatch.setattr(settings, "excel_model_root", str(tmp_path))
    monkeypatch.setattr(settings, "excel_model_enabled", True)
    monkeypatch.setattr(excel, "_CACHE", {})
    paths = {}
    assumption_name = "\u4f30\u503c\u5047\u8bbe"
    for ticker in ("NVDA", "AAPL", "PDD", "BRK.B"):
        holding, pdd = ticker == "BRK.B", ticker == "PDD"
        wb = Workbook()
        wb.active.title = "Summary"
        wb.active["A2"] = "\u5e01\u79cd: " + ("CNY" if pdd else "USD")
        a = wb.create_sheet(assumption_name)
        income = wb.create_sheet("Income")
        wb.create_sheet("Balance")
        wb.create_sheet("Cashflow")
        dcf = wb.create_sheet("DCF")
        for address, value in {
            "B12": 0.60, "B13": 0.05, "B14": 0.30, "B15": "=B12-B13-B14",
            "B18": 0.18 if pdd else 0.20, "B19": 0.012, "B20": 0.015,
            "B21": 0.01, "B25": 0.04, "B26": 0.05, "B27": 1.2,
            "B28": "=B25+B27*B26", "B29": 0.04, "B30": 0.10,
            "B31": "=B28*(1-B30)+B29*(1-B18)*B30", "B34": 0.03,
            "B37": 600 if pdd else 100, "B38": 10, "B39": -200,
        }.items():
            a[address] = value
        growth = [0.05, 0.05, 0.04, 0.03, 0.03] if holding else [0.75, 0.30, 0.18, 0.12, 0.08]
        for row, value in enumerate(growth, 5):
            a[f"B{row}"] = value
        if holding:
            a["B40"], a["B42"], a["B43"], a["B44"] = "HOLDING", 7090, 319.73, 0.10
            dcf["B9"] = f"={assumption_name}!B43"
            for col, row in zip("CDEF", range(5, 9)):
                dcf[f"{col}9"] = f"=B9*(1+{assumption_name}!B{row})"
        income["F3"], income["F4"] = "FY25", 1000
        folder = tmp_path / ticker.replace(".", "_")
        folder.mkdir()
        path = folder / f"DCF_{folder.name}_model.xlsx"
        wb.save(path)
        wb.close()
        paths[ticker] = path
    return paths
