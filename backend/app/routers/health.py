from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database import get_db

router = APIRouter(tags=["Health"])


@router.get("/api/v1/health")
def health_check(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    db.execute(text("SELECT 1"))
    return {
        "status": "ok",
        "service": settings.app_name,
        "environment": settings.app_env,
        "access": "demo" if settings.local_demo else "authenticated",
        "storage_backend": settings.storage_backend,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
