from fastapi import APIRouter, HTTPException, Query

from app.services.stock_news_service import get_stock_news

router = APIRouter(prefix="/company/{ticker}/news", tags=["stock-news"])


@router.get("")
def stock_news(ticker: str, days: int = 7, limit: int = Query(30, ge=1, le=60), refresh: bool = False):
    try:
        return get_stock_news(ticker, days=days, limit=limit, refresh=refresh)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
