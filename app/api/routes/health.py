from fastapi import APIRouter
from app.core.config import settings
from app.core.rate_limit import limiter
from app.services import ocr

router = APIRouter(tags=["meta"])

@router.get("/health")
@limiter.exempt   # public liveness probe — never inside the global /api/* bucket
def health() -> dict:
    return {"status": "ok", "app": settings.app_name,
            "version": settings.app_version, "env": settings.env,
            "ocr": ocr.status()}
