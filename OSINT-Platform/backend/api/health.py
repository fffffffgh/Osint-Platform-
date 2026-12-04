from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from backend.config import settings
from backend.core.scope_management import utc_now
from backend.database.session import get_db
from backend.schemas.system import HealthResponse
from backend.services import health_service

router = APIRouter(tags=["System"])


@router.get("/health", response_model=HealthResponse)
def health_check(
    response: Response,
    db: Session = Depends(get_db),
):
    components = {
        "postgres": health_service.check_postgres(db),
        "redis": health_service.check_redis(),
    }
    all_online = all(
        component.status == "online" for component in components.values()
    )

    if not all_online:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    offline = [
        name for name, component in components.items()
        if component.status != "online"
    ]
    message = (
        "Backend and dependencies are running"
        if all_online
        else f"Backend is running; unavailable dependencies: {', '.join(offline)}"
    )

    return HealthResponse(
        status="ok" if all_online else "degraded",
        application=settings.app_name,
        version=settings.app_version,
        message=message,
        timestamp=utc_now(),
        components=components,
    )
