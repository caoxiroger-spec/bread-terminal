"""DCF 相关 API。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.config import settings
from app.schemas.dcf import (
    CrossCheckRequest,
    CrossCheckResult,
    DCFCalculateRequest,
    DCFResultOut,
    ScenarioMatrixRequest,
    ScenarioMatrixResult,
    SensitivityRequest,
    SensitivityResult,
)
from app.services import company_service, dcf_service
from app.services.dcf_defaults import build_default_assumptions
from app.services.excel_model_service import list_models, load_model

router = APIRouter(prefix="/dcf", tags=["dcf"])



def _price_comparison(req: DCFCalculateRequest):
    from math import isfinite
    currency = (req.currency or "USD").upper()
    comparison = {
        "data_available": False, "market_price": None, "market_currency": None,
        "valuation_price": None, "valuation_currency": currency,
        "fx_rate": None, "reason": None, "source": None,
    }
    manual_price = dcf_service._assumption_map(req).get("current_price")
    if manual_price is not None:
        if not isfinite(manual_price) or manual_price <= 0:
            comparison["reason"] = "current_price must be finite and positive"
            return comparison
        comparison.update(data_available=True, market_price=manual_price, market_currency=currency,
                          valuation_price=manual_price, fx_rate=1.0, source="user")
        return comparison
    if not req.ticker:
        comparison["reason"] = "No ticker or current_price"
        return comparison
    try:
        market = company_service.get_market(req.ticker)
        price = float(market["price"])
        quote_currency = str(market.get("currency") or "").upper()
        if not isfinite(price) or price <= 0:
            raise ValueError("Invalid market price")
        comparison.update(market_price=price, market_currency=quote_currency, source="market_provider")
        if quote_currency == currency:
            comparison.update(
                data_available=True, valuation_price=price, fx_rate=1.0
            )
        else:
            from app.services import fx as fx_service
            converted = fx_service.convert(price, quote_currency, currency)
            if converted["value"] is None or converted["rate"] is None:
                comparison["reason"] = (
                    converted["error"]
                    or f"Unsupported or unknown quote currency: {quote_currency}"
                )
                return comparison
            comparison.update(
                data_available=True,
                valuation_price=converted["value"],
                fx_rate=converted["rate"],
                source="market_provider+fx",
            )
    except Exception as exc:
        comparison["reason"] = f"Market comparison unavailable: {exc}"
    return comparison


@router.post("/calculate", response_model=DCFResultOut)
def calculate(req: DCFCalculateRequest):
    try:
        comparison = _price_comparison(req)
        result = dcf_service.calculate(req, price=comparison["valuation_price"])
        result.price_comparison = comparison
        return result
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/scenario", response_model=DCFResultOut)
def scenario(req: DCFCalculateRequest):
    return calculate(req)


@router.post("/reverse")
def reverse_dcf(req: DCFCalculateRequest):
    """Reverse DCF:给定当前股价,反推市场隐含假设。"""
    try:
        comparison = _price_comparison(req)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not comparison["data_available"]:
        return {"data_available": False, "price_comparison": comparison}
    try:
        result = dcf_service.reverse_dcf(req, price=comparison["valuation_price"])
        result["price_comparison"] = comparison
        return result
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/sensitivity", response_model=SensitivityResult)
def sensitivity(req: SensitivityRequest):
    try:
        return dcf_service.sensitivity(req)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))



@router.get("/sensitivity")
def sensitivity_default(ticker: str = ""):
    if not ticker:
        raise HTTPException(status_code=400, detail="ticker required")
    defaults = build_default_assumptions(ticker)
    if not defaults.get("available"):
        raise HTTPException(status_code=400, detail=defaults.get("meta", {}).get("reason", "DCF inputs unavailable"))
    body = defaults.get("dcf_request")
    if not body:
        raise HTTPException(status_code=400, detail="Canonical DCF request unavailable")
    calc_req = DCFCalculateRequest(**body)
    asm = dcf_service._assumption_map(calc_req)
    wacc, g = asm["wacc"], asm["terminal_growth"]
    if wacc <= 0 or g >= wacc:
        raise HTTPException(status_code=400, detail="WACC must be positive and greater than terminal growth")
    # Adapt only the sampled grid spacing; never move the requested base point.
    step = min(0.01, (wacc - g) / 8, wacc / 4, (g + 1) / 4)
    x_range = [wacc + d * step for d in (-2, -1, 0, 1, 2)]
    y_range = [g + d * step / 2 for d in (-2, -1, 0, 1, 2)]
    assumptions = list(body["assumptions"]) + [
        {"key": key, "value": body[key], "source": "auto"} for key in
        ("base_revenue", "base_ebit", "base_da", "base_capex", "base_nwc_change")
    ]
    req = SensitivityRequest(
        **{key: body[key] for key in ("ticker", "currency", "forecast_years", "model_type",
                                      "discount_convention", "holding_projection_method")},
        assumptions=assumptions, x_range=x_range, y_range=y_range,
    )
    try:
        return dcf_service.sensitivity(req)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/cross-check", response_model=CrossCheckResult)
def cross_check(req: CrossCheckRequest):
    """多倍数交叉验证(DCF 与其他估值方法比对)。"""
    return dcf_service.cross_check(req)


@router.post("/scenario-matrix", response_model=ScenarioMatrixResult)
def scenario_matrix(req: ScenarioMatrixRequest):
    """三维情景矩阵:Revenue Growth × EBIT Margin × WACC。"""
    try:
        return dcf_service.scenario_matrix(req)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/default-assumptions")
def default_assumptions(ticker: str):
    """基于真实财务数据(trailing 12m + market snapshot)生成 DCF 默认假设。

    返回 base / bear / bull 三情景的全部 DCF 假设以及 balance_sheet / market meta,
    前端用此数据动态替换 DCF_DEFAULTS 硬编码值。
    """
    if not ticker:
        raise HTTPException(status_code=400, detail="ticker required")
    try:
        return build_default_assumptions(ticker)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/model")
def model_summary(ticker: str):
    """Return the linked active workbook and its parsed valuation audit trail."""
    if not ticker:
        raise HTTPException(status_code=400, detail="ticker required")
    model = load_model(ticker)
    if not model:
        raise HTTPException(status_code=404, detail="No active Excel model linked for this ticker")
    if model.get("available") is False:
        raise HTTPException(status_code=422, detail=model.get("error", "Excel model unavailable"))
    return model


@router.get("/models")
def linked_models():
    """List all active workbooks discovered under EXCEL_MODEL_ROOT."""
    return {"data_available": True, "root": str(settings.excel_model_dir()), "models": list_models()}
