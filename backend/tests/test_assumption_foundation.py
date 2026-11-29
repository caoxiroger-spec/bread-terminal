from copy import deepcopy
from datetime import datetime, timezone, timedelta
import pytest
from app.services import assumption_foundation as foundation, workbook_workspace as workspace
from app.services import assumption_suggestions as suggestions, macro_rates


def source():
    labels = [("无风险利率 (Rf)", .0469), ("股权风险溢价 (ERP)", .042), ("Beta", 1.45), ("股权成本 (Ke)", "=B1+B2*B3"), ("税前债务成本 (Kd)", .05), ("债务权重", .08), ("有效税率", .17), ("WACC", "=B4"), ("永续增长率 (g)", .03), ("收入增长率", .75)]
    cells = {}
    for row, (label, value) in enumerate(labels, 1):
        for column, raw in [(1,label),(2,value)]:
            key = f"假设!{'A' if column == 1 else 'B'}{row}"
            cells[key] = dict(key=key,sheet="假设",row=row,column=column,raw=raw,label=label,formula=raw if isinstance(raw,str) and raw.startswith("=") else None,format="0.00%" if row != 3 else "0.00",editable=column == 2)
    return dict(cells=cells,roles={"assumptions":"假设"},sheets=[])


@pytest.fixture
def setup(monkeypatch):
    from app.services import public_assumption_sources
    monkeypatch.setattr(public_assumption_sources, "add_public_references", lambda ticker,currency,rows,rates,source,refresh=False: rows)
    src=source()
    doc={"revision":0,"source_conflicts":[],"cases":{"bear":{},"base":{},"bull":{}}}
    store=[]
    today=datetime.now(timezone.utc).date().isoformat()
    rates={"ust10y":{"value":.0496,"date":today},"fed_funds":{"lower":.0375,"upper":.04}}
    monkeypatch.setattr(workspace,"template",lambda ticker:src)
    monkeypatch.setattr(workspace,"get_document",lambda ticker:doc)
    monkeypatch.setattr(suggestions,"catalog_info",lambda ticker:{"currency":"USD"})
    monkeypatch.setattr(macro_rates,"get_rates",lambda *a,**k:rates)
    monkeypatch.setattr(macro_rates,"get_events",lambda *a,**k:{"items":[]})
    def persist(ticker,produced,document,conflicts):
        store[:]=[{**p,"suggestion_id":f"s{i}","status":"new"} for i,p in enumerate(produced)]
    monkeypatch.setattr(suggestions,"_persist",persist)
    monkeypatch.setattr(suggestions,"list_suggestions",lambda ticker:{"items":store})
    monkeypatch.setattr(workspace,"save_document",lambda *a,**k:pytest.fail("Never save a model during scan"))
    return src,doc,rates,store


def test_rows_are_actual_fields_include_formulas_tax_terminal_not_revenue():
    rows=foundation.discount_cells(source())
    assert len(rows)==9
    assert any(r["label"]=="WACC" and r["formula"] for r in rows)
    assert any(r["label"]=="有效税率" for r in rows)
    assert not any(r["label"]=="收入增长率" for r in rows)


def test_automatic_scan_never_changes_model_and_only_rf_kd(setup):
    src,doc,rates,store=setup
    before=deepcopy((src,doc))
    result=foundation.get_foundation("NVDA")
    assert (src,doc)==before
    assert {p["cell_key_name"] for p in result["items"]}=={"rf","kd"}
    assert result["items"][0]["targets"]["base"]["after"]==pytest.approx(.0496)
    assert result["ai_available"] is False


def test_scenario_threshold_uses_saved_values_not_originals(setup):
    src,doc,rates,store=setup
    doc["cases"]["base"]["假设!B1"]={"value":.0496}
    result=foundation.get_foundation("NVDA")
    assert all("base" not in p["targets"] for p in result["items"])
    assert all("bear" in p["targets"] for p in result["items"])


@pytest.mark.parametrize("days",[8,-1])
def test_stale_or_future_market_data_never_produces_targets(setup,days):
    setup[2]["ust10y"]["date"]=(datetime.now(timezone.utc).date()-timedelta(days=days)).isoformat()
    assert not foundation.get_foundation("NVDA")["items"]


def test_cny_does_not_use_us_treasury(setup,monkeypatch):
    monkeypatch.setattr(suggestions,"catalog_info",lambda ticker:{"currency":"CNY"})
    assert not foundation.get_foundation("PDD")["items"]


def test_debt_repricing_is_capped(setup):
    setup[2]["ust10y"]["value"]=.10
    result=foundation.get_foundation("NVDA")
    kd=next(p for p in result["items"] if p["cell_key_name"]=="kd")
    assert kd["targets"]["base"]["after"]==pytest.approx(.06)


def test_foundation_route_reads_without_saving(setup):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.workbooks import router
    app=FastAPI()
    app.include_router(router,prefix="/api")
    response=TestClient(app).get("/api/workbooks/NVDA/foundation?refresh=true")
    assert response.status_code==200
    assert len(response.json()["rows"])==9
    assert setup[1]["revision"]==0


def test_ten_bp_threshold_suggests_live_like_gap(setup):
    setup[2]["ust10y"]["value"] = .0492
    result = foundation.get_foundation("NVDA")
    rf = next(item for item in result["items"] if item["cell_key_name"] == "rf")
    assert rf["targets"]["base"]["after"] == pytest.approx(.0492)
    assert "10bp" in result["policy_rule"]
    assert "25bp" not in result["policy_rule"]


def test_nine_bp_gap_does_not_suggest(setup):
    setup[2]["ust10y"]["value"] = .0478
    result = foundation.get_foundation("NVDA")
    assert not [item for item in result["items"] if item.get("cell_key_name") == "rf"]

NVDA_TAX_REASON = "管理层指引: Q2 FY27营收~$910亿；FY27一致预期$3913亿(+81%)。本模型FY+1取75%（低于共识，考虑产能制约）。毛利率指引75%±50bps，税率指引区间7-19%（长期17%）。"
NVDA_TAX_EVIDENCE = "FY21-25有效税率实际: 2022: 1.9%, 2023: -4.5%, 2024: 12.0%, 2025: 13.3%, 2026: 15.1%；5年均值 7.6%"


def test_tax_basis_keeps_only_tax_guidance_and_history():
    basis = foundation.field_basis("有效税率", NVDA_TAX_REASON, NVDA_TAX_EVIDENCE)
    assert basis["relevant_reason"] == "税率指引区间7-19%（长期17%）"
    assert "营收" not in basis["relevant_reason"]
    assert "毛利率" not in basis["relevant_reason"]
    assert "一致预期" not in basis["relevant_reason"]
    assert "FY+1" not in basis["relevant_reason"]
    assert "有效税率实际" in basis["relevant_evidence"]
    assert basis["omitted_unrelated"] is True
    assert "管理层指引" in basis["attribution"]


def test_tax_basis_does_not_pad_when_c_column_has_no_tax_guidance():
    basis = foundation.field_basis(
        "有效税率",
        "管理层指引: Q1 FY26营收+10-12%；FY26一致预期$4409亿(+6.1%)。毛利率指引46-47%。$5000亿美国投资计划推升D&A/CapEx。",
        "FY21-25有效税率实际: 2021: 13.3%",
    )
    assert basis["relevant_reason"] == ""
    assert "营收" not in basis["relevant_reason"]
    assert "13.3%" in basis["relevant_evidence"]
    assert "未包含本字段的独立依据" in basis["gap"]


def test_field_basis_splits_mixed_margin_and_tax_clause():
    basis = foundation.field_basis("有效税率", "非GAAP毛利率指引58.25-59.25%，税率~12%。", "")
    assert basis["relevant_reason"] == "税率~12%"
    assert "毛利率" not in basis["relevant_reason"]


def test_field_specific_notes_are_kept_for_rf_erp_beta_and_g():
    rf = foundation.field_basis("无风险利率 (Rf)", "依据：美国10年期国债收益率（2026-08约4.69%），随利率环境定期更新。", "")
    assert "4.69%" in rf["relevant_reason"] and "定期更新" in rf["relevant_reason"]
    erp = foundation.field_basis("股权风险溢价 (ERP)", "依据：成熟市场ERP约4.2%-4.5%，取4.2%（Damodaran口径）。", "")
    assert "Damodaran" in erp["relevant_reason"]
    beta = foundation.field_basis("Beta", "依据：5年周度回归（vs标普500）。NVDA 1.45 / ARM 1.35 / PDD 1.20 已按长期波动率校准，其余为交易所披露值。", "")
    assert "1.45" in beta["relevant_reason"]
    growth = foundation.field_basis("永续增长率 (g)", "依据：永续增长率g应≤长期名义GDP增速（美国~4-4.5%）；g越接近WACC，终值越敏感，敏感性分析见对应sheet。", "")
    assert "名义GDP" in growth["relevant_reason"] and "终值" in growth["relevant_reason"]


def test_formula_and_empty_rows_state_missing_basis_clearly():
    wacc = foundation.field_basis("WACC = Ke×(E/D+E) + Kd×(1-t)×(D/D+E)", "", "", formula="=B28*(1-B30)+B29*(1-B18)*B30")
    assert not wacc["relevant_reason"] and "公式" in wacc["gap"]
    kd = foundation.field_basis("税前债务成本 (Kd)", "", "")
    assert "未填写本字段的独立依据" in kd["gap"]


def test_revision_note_explains_missing_timestamp_on_original():
    note = foundation.revision_note({"revision": 0, "updated_at": None})
    assert note["available"] is False
    assert "尚无已保存修订" in note["display"]
    assert "时间不可用" not in note["display"]
    parsed = foundation.revision_note({"revision": 1, "updated_at": "2026-11-25T03:00:00+00:00"})
    assert parsed["available"] is True
    bad = foundation.revision_note({"revision": 2, "updated_at": "not-a-date"})
    assert bad["available"] is False and "无法解析" in bad["display"]


def test_foundation_rows_expose_filtered_basis_not_bundled_reason(setup):
    src, doc, rates, store = setup
    tax = next(cell for cell in src["cells"].values() if cell["label"] == "有效税率" and cell["column"] == 2)
    tax["reason"] = NVDA_TAX_REASON
    tax["evidence"] = NVDA_TAX_EVIDENCE
    result = foundation.get_foundation("NVDA")
    row = next(item for item in result["rows"] if item["label"] == "有效税率")
    assert "营收" not in row["basis"]["relevant_reason"]
    assert "税率指引区间7-19%" in row["basis"]["relevant_reason"]
    assert "尚无已保存修订" in result["revision_note"]["display"]
    assert "25bp" not in result["policy_rule"] and "10bp" in result["policy_rule"]
