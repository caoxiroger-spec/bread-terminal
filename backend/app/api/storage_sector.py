"""Local memory industry read model and nonblocking refresh trigger."""
from fastapi import APIRouter, Request

from app.services import storage_sector
from app.security import reject_untrusted_origin

router = APIRouter(prefix="/storage-sector", tags=["storage-sector"])


@router.get("")
def get_sector():
    return storage_sector.snapshot()


@router.post("/refresh", status_code=202)
def refresh(request: Request):
    reject_untrusted_origin(request)
    return storage_sector.request_refresh("launcher-or-manual")
