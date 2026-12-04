from pathlib import Path

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.config import settings
from backend.core.scope_management import utc_now
from backend.database.session import get_db
from backend.schemas.system import ComponentStatus, SystemStatusResponse
from backend.services import health_service

BASE_DIR = Path(__file__).resolve().parent.parent.parent

router = APIRouter(prefix="/system", tags=["System"])


@router.get("/status", response_model=SystemStatusResponse)
def system_status(db: Session = Depends(get_db)):
    components = {
        "backend": ComponentStatus(
            status="online",
            message="FastAPI backend is running",
        ),
        "postgres": health_service.check_postgres(db),
        "redis": health_service.check_redis(),
        "workers": ComponentStatus(
            status="not_configured",
            message="Celery workers will be introduced in Stage 3 (Job Engine)",
        ),
    }
    return SystemStatusResponse(
        application=settings.app_name,
        version=settings.app_version,
        debug=settings.debug,
        timestamp=utc_now(),
        components=components,
        resources=health_service.collect_resources(BASE_DIR),
    )
