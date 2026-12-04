from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.database.session import get_db
from backend.schemas.audit import (
    AuditAction,
    AuditEntityType,
    AuditEventListResponse,
)
from backend.services import audit_service

router = APIRouter(prefix="/audit", tags=["Audit"])


@router.get("", response_model=AuditEventListResponse)
def list_audit_events(
    entity_type: AuditEntityType | None = Query(default=None),
    entity_id: UUID | None = Query(default=None),
    project_id: UUID | None = Query(default=None),
    case_id: UUID | None = Query(default=None),
    action: AuditAction | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    items, total = audit_service.list_events(
        db,
        entity_type=entity_type,
        entity_id=entity_id,
        project_id=project_id,
        case_id=case_id,
        action=action,
        limit=limit,
        offset=offset,
    )
    return AuditEventListResponse(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
    )
