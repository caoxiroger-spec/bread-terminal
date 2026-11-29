from typing import Any
from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field
from app.services import workbook_workspace as workspace, excel_model_service
from app.services import workbook_monitor, comparable_companies
from app.services import filing_facts, filing_sync
from app.services import management_briefing
from app.services import market_opinions
from app.services import workbook_news_monitor
from app.services import workbook_portfolio

router = APIRouter(prefix="/workbooks", tags=["workbooks"])


class Draft(BaseModel):
    cases: dict[str, dict[str, dict[str, Any]]]
    revision: int = Field(0, ge=0)
    message: str = Field("", max_length=2000)
    accept_source_changes: bool = False
    source_fingerprint: str | None = None


class FilingSync(BaseModel):
    keys: list[str] = Field(default_factory=list, max_length=2000)
    revision: int = Field(0, ge=0)
    enabled: bool = False



class SuggestionRefresh(BaseModel):
    ai: bool = False
    force: bool = True


class SuggestionDismiss(BaseModel):
    note: str = Field("", max_length=500)


class NewWorkbook(BaseModel):
    ticker: str
    template_ticker: str
    company_name: str = Field(min_length=1, max_length=160)


class PeerSelection(BaseModel):
    peers: list[str] = Field(default_factory=list, max_length=21)


def call(function, *args):
    try:
        return function(*args)
    except workspace.Conflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("")
def catalog():
    return workspace.list_models()


@router.post("")
def create(draft: NewWorkbook):
    return call(workspace.create_from_template, draft.ticker, draft.template_ticker, draft.company_name)


@router.get("/monitor/overview")
def overview():
    return workbook_monitor.overview()


@router.get("/monitor/events")
def events():
    return workbook_monitor.recent_events()


@router.get("/monitor/news-events")
def news_events():
    return workbook_news_monitor.recent()


@router.get("/portfolio/export")
def portfolio_export():
    """核心持仓汇总:每只股票已保存修订的三情景结果,由原工作簿公式计算。"""
    content = call(workbook_portfolio.build_portfolio)
    return Response(content, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="DCF_portfolio_summary.xlsx"'})



@router.post("/macro/public-refresh")
def refresh_public_assumption_references():
    from app.services import public_assumption_sources
    return public_assumption_sources.request_refresh()


@router.get("/macro/rates")
def macro_rates_view(currency: str = "USD", refresh: bool = False):
    from app.services import macro_rates
    return macro_rates.get_rates(currency, refresh)


@router.get("/macro/events")
def macro_events_view(refresh: bool = False):
    from app.services import macro_rates
    return macro_rates.get_events(refresh)


@router.get("/{ticker}/status")
def status(ticker: str):
    document = call(workspace.get_document, ticker)
    return {key: document.get(key) for key in ("ticker", "revision", "updated_at", "source_fingerprint_current", "source_conflicts")}


@router.get("/{ticker}/quote")
def quote(ticker: str, currency: str = "USD"):
    return call(workbook_monitor.quote, ticker, currency)


@router.get("/{ticker}/comparables")
def comparables(ticker: str):
    return call(comparable_companies.get_comparables, workspace.canonical(ticker))


@router.put("/{ticker}/comparables")
def set_comparables(ticker: str, draft: PeerSelection):
    return call(comparable_companies.save_selection, workspace.canonical(ticker), draft.peers)


@router.get("/{ticker}/management")
def management(ticker: str, refresh: bool = False):
    return call(management_briefing.get_briefing, workspace.canonical(ticker), refresh)


@router.get("/{ticker}/opinions")
def opinions(ticker: str):
    return call(market_opinions.get_opinions, workspace.canonical(ticker))


@router.get("/{ticker}/filing-facts")
def facts(ticker: str, refresh: bool = False):
    return call(filing_facts.get_facts, workspace.canonical(ticker), refresh)


@router.get("/{ticker}/filing-review")
def filing_review(ticker: str, refresh: bool = False):
    return call(filing_sync.preview, workspace.canonical(ticker), refresh)


@router.post("/{ticker}/filing-sync")
def sync_filings(ticker: str, draft: FilingSync):
    return call(filing_sync.synchronize, workspace.canonical(ticker), draft.revision, draft.keys)


@router.put("/{ticker}/filing-sync")
def configure_filings(ticker: str, draft: FilingSync):
    return call(filing_sync.set_configuration, workspace.canonical(ticker), draft.enabled, draft.keys)



@router.get("/{ticker}/suggestions")
def list_assumption_suggestions(ticker: str):
    from app.services import assumption_suggestions
    return call(assumption_suggestions.list_suggestions, ticker)


@router.post("/{ticker}/suggestions/refresh")
def refresh_assumption_suggestions(
    ticker: str, draft: SuggestionRefresh | None = None
):
    from app.services import assumption_suggestions
    draft = draft or SuggestionRefresh()
    return call(assumption_suggestions.refresh, ticker, draft.ai, draft.force)


@router.post("/{ticker}/suggestions/{suggestion_id}/dismiss")
def dismiss_assumption_suggestion(
    ticker: str, suggestion_id: str, draft: SuggestionDismiss | None = None
):
    from app.services import assumption_suggestions
    draft = draft or SuggestionDismiss()
    return call(assumption_suggestions.dismiss, ticker, suggestion_id, draft.note)


@router.post("/{ticker}/suggestions/{suggestion_id}/restore")
def restore_assumption_suggestion(ticker: str, suggestion_id: str):
    from app.services import assumption_suggestions
    return call(assumption_suggestions.restore, ticker, suggestion_id)


@router.get("/{ticker}/forward-pe")
def forward_pe_view(ticker: str):
    from app.services import forward_pe as forward_pe_service
    return call(forward_pe_service.compute, ticker)


@router.get("/{ticker}/foundation")
def assumption_foundation_view(ticker: str, refresh: bool = False):
    from app.services import assumption_foundation
    return call(assumption_foundation.get_foundation, ticker, refresh)


@router.get("/{ticker}")
def get_document(ticker: str):
    return call(workspace.get_document, ticker)


@router.put("/{ticker}")
def save(ticker: str, draft: Draft):
    return call(workspace.save_document, ticker, draft.revision, draft.cases, draft.message, draft.accept_source_changes, draft.source_fingerprint)


@router.post("/{ticker}/calculate")
def calculate(ticker: str, draft: Draft):
    return call(workspace.calculate, ticker, draft.cases)


@router.get("/{ticker}/revisions")
def revisions(ticker: str):
    return call(workspace.revisions, ticker)


@router.get("/{ticker}/export")
def export(ticker: str, case: str = "base", revision: int = 0, incomplete: bool = False):
    content, name = call(workspace.export_original, ticker, case, revision, incomplete)
    return Response(content, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})
