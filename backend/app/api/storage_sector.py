"""Local memory industry read model and nonblocking refresh trigger."""
from fastapi import APIRouter, Request, HTTPException
from app.services import storage_sector
from app.config import settings

router = APIRouter(prefix='/storage-sector', tags=['storage-sector'])

@router.get('')
def get_sector():
    return storage_sector.snapshot()

@router.post('/refresh', status_code=202)
def refresh(request: Request):
    origin = request.headers.get('origin')
    # Follow the private-workbook same-origin policy; no external refresh abuse.
    if origin:
        from urllib.parse import urlparse
        parsed = urlparse(origin)
        if origin != settings.frontend_origin and parsed.hostname not in ('localhost', '127.0.0.1'):
            raise HTTPException(403, '仅允许本地工作台刷新')
    return storage_sector.request_refresh('launcher-or-manual')
