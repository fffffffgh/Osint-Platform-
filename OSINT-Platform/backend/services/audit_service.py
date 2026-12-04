from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.models.audit_event import AuditEvent

DEFAULT_ACTOR = "local_user"


def record_event(
    db: Session,
    *,
    action: str,
    entity_type: str,
    entity_id: UUID,
    project_id: UUID | None = None,
    case_id: UUID | None = None,
    details: dict[str, Any] | None = None,
    actor: str = DEFAULT_ACTOR,
) -> AuditEvent:
    """
    Add an audit event inside the caller's transaction.

    Does not commit: the mutation and its audit record commit or roll back
    together.
    """
    event = AuditEvent(
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        project_id=project_id,
        case_id=case_id,
        details=details or {},
        actor=actor,
    )
    db.add(event)
    return event


def list_events(
    db: Session,
    *,
    entity_type: str | None = None,
    entity_id: UUID | None = None,
    project_id: UUID | None = None,
    case_id: UUID | None = None,
    action: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[AuditEvent], int]:
    query = select(AuditEvent)

    if entity_type is not None:
        query = query.where(AuditEvent.entity_type == entity_type)
    if entity_id is not None:
        query = query.where(AuditEvent.entity_id == entity_id)
    if project_id is not None:
        query = query.where(AuditEvent.project_id == project_id)
    if case_id is not None:
        query = query.where(AuditEvent.case_id == case_id)
    if action is not None:
        query = query.where(AuditEvent.action == action)

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0

    items = list(
        db.scalars(
            query.order_by(AuditEvent.occurred_at.desc(), AuditEvent.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return items, total
