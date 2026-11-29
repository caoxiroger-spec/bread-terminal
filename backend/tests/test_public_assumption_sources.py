from copy import deepcopy
from datetime import date, timedelta
import json, math
import pytest
from app.services import public_assumption_sources as public
from app.services import workbook_workspace as workspace


@pytest.fixture(autouse=True)
def isolated_cache(tmp_path,monkeypatch):
    monkeypatch.setattr(public,"CACHE_PATH",tmp_path/"public.json")
    monkeypatch.setattr(public,"_cache",{})
    monkeypatch.setattr(public,"_loaded",True)
    monkeypatch.setattr(public,"_key_locks",{})


def test_erp_reads_latest_year_and_fcfe_column():
    text='<p>Date : January 2026</p><table><tr><td>Year</td><td>Implied ERP (FCFE)</td></tr><tr><td>2024</td><td>4.33%</td></tr><tr><td>2025</td><td>4.23%</td></tr></table>'
    result=public.parse_erp(text)
    assert result["value"]==pytest.approx(.0423)
    assert result["observed_at"]=="2025-12-31"
    assert result["published_at"]=="January 2026"
    assert "年度" in result["frequency"]
    assert result["source_url"].startswith("https://pages.stern.nyu.edu")


def test_gdp_is_historical_cagr_not_a_terminal_forecast():
    result=public.parse_gdp("observation_date,GDP\n2016-07-01,100\n2026-07-01,200\n")
    assert result["value"]==pytest.approx(2**.1-1)
    assert result["can_adopt"] is False
    assert "不是永续增长预测" in result["method"]


def test_beta_reproducible_weekly_ols_and_excludes_open_week():
    current=date.today()-timedelta(days=date.today().weekday())
    stock=[];market=[];a=b=100
    for i in range(131):
        day=current-timedelta(weeks=131-i)
        market.append([day.isoformat(),b]);stock.append([day.isoformat(),a])
        change=.003+math.sin(i)*.025
        b*=1+change;a*=1+2*change+.001
    stock.append([current.isoformat(),999999]);market.append([current.isoformat(),.01])
    result=public.beta_reference({"prices":stock,"source_url":"https://price/stock"},{"prices":market,"source_url":"https://price/benchmark"})
    assert result["value"]==pytest.approx(2)
    assert result["sample_count"]==130
    assert result["observed_at"]<current.isoformat()
    assert result["benchmark_source_url"]=="https://price/benchmark"
    assert "OLS" in result["method"]


def test_beta_requires_enough_matched_adjusted_prices():
    with pytest.raises(ValueError,match="104"):
        public.beta_reference({"prices":[]},{"prices":[]})


def test_refresh_reuses_short_cache_then_refetches_and_preserves_last_success():
    calls=[]
    def load():calls.append(1);return {"value":.0423,"observed_at":"2025-12-31"}
    first=public.cached("erp",load)
    public.cached("erp",load)
    assert len(calls)==1
    second=public.cached("erp",load,True)
    assert len(calls)==2 and second["value"]==first["value"]
    def broken():raise ValueError("public source unavailable")
    fallback=public.cached("erp",broken,True)
    assert fallback["value"]==first["value"]
    assert fallback["retrieved_at"]==second["retrieved_at"]
    assert fallback["stale"] is True
    assert "unavailable" in fallback["error"]
    assert json.loads(public.CACHE_PATH.read_text())["erp"]["value"]==.0423


def test_failure_without_previous_value_is_explicit_gap():
    def broken():raise ValueError("No source")
    result=public.cached("missing",broken)
    assert result["value"] is None and result["retrieved_at"] is None and result["stale"]


def test_observation_expiry_disables_adoption():
    today=date.today()
    ref={"value":.04,"observed_at":(today-timedelta(days=9)).isoformat(),"can_adopt":True}
    result=public.attach_status(ref,{"stale":False,"retrieved_at":public.now()},7)
    assert result["stale"] and not result["can_adopt"]


def sec_body():
    end="2026-07-26";start="2026-04-27";accn="0001045810-26-000075"
    def point(value,day=end,begin=None,unit="USD"):
        row={"val":value,"end":day,"filed":"2026-08-26","form":"10-Q","accn":accn}
        if begin:row["start"]=begin
        return {"units":{unit:[row]}}
    tags={
      "IncomeTaxExpenseBenefit":point(20,begin=start),
      "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest":point(100,begin=start),
      "LongTermDebt":point(1000),
      "LongTermDebtNoncurrent":point(900),
      "LongTermDebtCurrent":point(100),
      "InterestExpenseNonoperating":point(10,begin=start),
    }
    tags["LongTermDebt"]["units"]["USD"].append({"val":800,"end":"2026-04-26","filed":"2026-05-27","form":"10-Q","accn":accn})
    return {"cik":1045810,"facts":{"us-gaap":tags,"dei":{"EntityCommonStockSharesOutstanding":point(100,unit="shares")}}}


def test_sec_tax_joins_same_period_and_debt_does_not_double_count():
    body=sec_body()
    result=public.financial_references(body,"0001045810","USD",{})["references"]
    assert result["tax_rate"]["value"]==pytest.approx(.20)
    assert result["tax_rate"]["observed_at"]=="2026-07-26"
    assert result["tax_rate"]["published_at"]=="2026-08-26"
    assert result["debt_value"]["value"]==1000
    assert result["kd"]["value"]==pytest.approx(10*365/91/900)
    assert not result["tax_rate"]["can_adopt"]
    assert "所得税费用" in result["tax_rate"]["method"] and "营收" not in result["tax_rate"]["method"]


def test_sec_tax_refuses_mismatched_currency_or_period_or_identity():
    body=sec_body()
    assert "tax_rate" not in public.financial_references(body,"0001045810","CNY",{})["references"]
    body["facts"]["us-gaap"]["IncomeTaxExpenseBenefit"]["units"]["USD"][0]["start"]="2026-01-01"
    assert "tax_rate" not in public.financial_references(body,"0001045810","USD",{})["references"]
    with pytest.raises(ValueError,match="身份"):
        public.financial_references(body,"123","USD",{})


def test_missing_public_components_never_use_model_parameters(monkeypatch):
    monkeypatch.setattr(public,"references",lambda *a,**k:{key:public.gap("missing") for key in ["erp","beta","g","tax_rate","kd","debt_weight"]})
    monkeypatch.setattr(workspace,"calculate",lambda *a,**k:pytest.fail("Must not calculate missing references using old model constants"))
    rows=[{"key":"假设!B1","label":"WACC","formula":"=B2+B3","raw":"=B2+B3"}]
    result=public.add_public_references("NVDA","USD",rows,{"ust10y":{"value":.04,"date":date.today().isoformat()}},{})
    assert result[0]["public_reference"]["value"] is None
    assert "未用工作簿旧参数" in result[0]["public_reference"]["method"]


def test_formula_reference_uses_workbook_formula_and_public_inputs(monkeypatch):
    vals={"rf":.04,"erp":.05,"beta":2.,"kd":.03,"tax_rate":.2,"debt_weight":.1}
    refs={k:{"value":v,"observed_at":date.today().isoformat(),"source":"public","source_url":"https://source/"+k,"stale":False} for k,v in vals.items()}
    monkeypatch.setattr(public,"references",lambda *a,**k:refs)
    def calculate(ticker,cases):
        assert cases["base"]["假设!B1"]["value"]==.04
        assert cases["base"]["假设!B2"]["value"]==.05
        return {"cases":{"base":{"values":{"假设!B7":.14,"假设!B8":.1284}}}}
    monkeypatch.setattr(workspace,"calculate",calculate)
    monkeypatch.setattr(workspace,"save_document",lambda *a,**k:pytest.fail("No save"))
    labels=["无风险利率","股权风险溢价","Beta","税前债务成本","有效税率","债务权重","股权成本","WACC"]
    rows=[{"key":f"假设!B{i}","label":label,"formula":"=original_formula" if i>=7 else None} for i,label in enumerate(labels,1)]
    result=public.add_public_references("NVDA","USD",rows,{"ust10y":{"value":.04,"date":date.today().isoformat()}},{})
    wacc=result[-1]["public_reference"]
    assert wacc["value"]==.1284 and wacc["method"].startswith("=original_formula")
    assert set(wacc["inputs"])==set(vals)
    assert not wacc["can_adopt"]


def test_public_refresh_route_starts_background_only(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.workbooks import router
    monkeypatch.setattr(public,"request_refresh",lambda:{"status":"started","model_writes":False})
    app=FastAPI();app.include_router(router,prefix="/api")
    data=TestClient(app).post("/api/workbooks/macro/public-refresh",json={}).json()
    assert data["status"]=="started" and data["model_writes"] is False


def test_partial_financial_refresh_preserves_missing_component_as_stale():
    previous=public.cached("sec",lambda:{"references":{"tax_rate":{"value":.2,"observed_at":date.today().isoformat()}},"value":1},True)
    new=public.cached("sec",lambda:{"references":{"kd":{"value":.03,"observed_at":date.today().isoformat()}},"value":1},True)
    assert set(new["references"])=={"tax_rate","kd"}
    tax=public.attach_status(new["references"]["tax_rate"],new,200)
    assert tax["value"]==.2 and tax["stale"]
    assert tax["retrieved_at"]==previous["references"]["tax_rate"]["component_retrieved_at"]
    assert "本次公开源缺失" in tax["error"]


@pytest.mark.parametrize("model,market",[(.0469,.0479),(.0479,.0469),(.0486,.0496)])
def test_rf_ten_bp_boundary_is_float_safe(model,market):
    from app.services import macro_rates
    cards=macro_rates.macro_suggestions(rf=model,kd=.05,debt_weight=.1,currency="USD",rates={"ust10y":{"value":market,"date":date.today().isoformat()}},events={"items":[]})
    assert any(card.get("cell_key_name")=="rf" and card.get("after") is not None for card in cards)
