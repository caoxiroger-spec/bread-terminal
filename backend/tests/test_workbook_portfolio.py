"""核心持仓汇总由工作簿公式结果生成,替代手工表。"""
from __future__ import annotations

import io

import pytest
from openpyxl import load_workbook
from sqlalchemy import create_engine

from app.services import workbook_portfolio as portfolio, workbook_workspace as workspace


@pytest.mark.parametrize("upside, expected", [(0.2, "低估"), (0.15, "合理"), (0.0, "合理"), (-0.1, "高估"), (-0.5, "高估"), (None, None)])
def test_rating_thresholds_match_workbook_summary(upside, expected):
    assert portfolio.rating(upside) == expected


@pytest.fixture
def isolated_workspace(tmp_path, monkeypatch, real_workbooks):
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setattr(workspace, "engine", engine)
    monkeypatch.setattr(workspace, "MODEL_STORAGE", tmp_path / "models")
    yield
    engine.dispose()


def test_portfolio_rows_come_from_workbook_formulas(isolated_workspace):
    rows = {row["ticker"]: row for row in portfolio.portfolio_rows()}
    nvda = rows["NVDA"]
    assert nvda["name"] == "NVIDIA Corporation" and nvda["currency"] == "USD" and nvda["revision"] == 0
    assert nvda["base"] == pytest.approx(189.10556125405, rel=1e-9)
    assert nvda["bear"] == nvda["base"] == nvda["bull"]  # 未保存情景差异时三情景同源
    assert nvda["price"] == 237.47 and nvda["rating"] == "高估"
    assert 0 < nvda["terminal_share"] < 1 and nvda["engine_available"]
    brk = rows["BRK.B"]
    assert brk["model_type"] == "HOLDING" and brk["base"] == pytest.approx(529.389784827009, rel=1e-9)
    assert any("non-compounding" in note for note in brk["notes"])


def test_portfolio_workbook_lists_every_model_without_advice(isolated_workspace):
    content = portfolio.build_portfolio()
    wb = load_workbook(io.BytesIO(content), data_only=True)
    ws = wb["估值汇总"]
    header = [cell.value for cell in ws[4]]
    assert header[:3] == ["股票", "名称", "币种"] and "评级" in header and "持仓分类" not in header
    tickers = [ws.cell(row=r, column=1).value for r in range(5, ws.max_row + 1)]
    assert len(tickers) == len(workspace.list_models()) and "NVDA" in tickers and "PDD" in tickers
    assert "不构成投资建议" in "".join(str(c.value) for c in wb["说明"]["A"] if c.value)
