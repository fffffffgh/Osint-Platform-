from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.core.scope_management import (
    ScopeEvaluation,
    compute_effective_status,
    evaluate_scope,
    utc_now,
    validate_status_transition,
)
from backend.models.case import Case
from backend.models.project import Project
from backend.models.scope import Scope
from backend.schemas.common import DeletedFilter
from backend.schemas.scope import ScopeCreate, ScopeStatusUpdate, ScopeUpdate
from backend.services import audit_service, case_service
from backend.services.common import (
    apply_deleted_filter,
    commit_or_raise,
    diff_snapshots,
    snapshot_fields,
)
from backend.services.errors import (
    BusinessValidationError,
    ConflictError,
    NotFoundError,
)

AUDITED_FIELDS = [
    "name",
    "description",
    "allowed_targets",
    "excluded_targets",
    "allowed_tools",
    "restrictions",
    "starts_at",
    "expires_at",
    "status",
]


def _active_parents_clause():
    return Scope.case.has(
        Case.deleted_at.is_(None) & Case.project.has(Project.deleted_at.is_(None))
    )


def _load_context(db: Session, scope: Scope) -> tuple[UUID, UUID | None]:
    case = db.get(Case, scope.case_id)
    project_id = case.project_id if case is not None else None
    return scope.case_id, project_id


def list_scopes(
    db: Session,
    case_id: UUID,
    *,
    deleted: DeletedFilter = "exclude",
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[Scope], int]:
    case_service.require_case(db, case_id)

    query = apply_deleted_filter(
        select(Scope).where(Scope.case_id == case_id),
        Scope,
        deleted,
    )
    if deleted == "exclude":
        query = query.where(_active_parents_clause())

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0

    items = list(
        db.scalars(
            query.order_by(Scope.created_at.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return items, total


def get_scope(
    db: Session,
    scope_id: UUID,
    *,
    include_deleted: bool = False,
) -> Scope | None:
    query = select(Scope).where(Scope.id == scope_id)
    if not include_deleted:
        query = query.where(Scope.deleted_at.is_(None), _active_parents_clause())
    return db.scalar(query)


def require_scope(
    db: Session,
    scope_id: UUID,
    *,
    include_deleted: bool = False,
) -> Scope:
    scope = get_scope(db, scope_id, include_deleted=include_deleted)
    if scope is None:
        raise NotFoundError("Scope not found", code="scope_not_found")
    return scope


def create_scope(db: Session, case_id: UUID, payload: ScopeCreate) -> Scope:
    case_service.require_case(db, case_id)

    scope = Scope(case_id=case_id, **payload.model_dump())
    db.add(scope)
    db.flush()

    case_id_value, project_id = _load_context(db, scope)
    audit_service.record_event(
        db,
        action="create",
        entity_type="scope",
        entity_id=scope.id,
        project_id=project_id,
        case_id=case_id_value,
        details={"attributes": snapshot_fields(scope, AUDITED_FIELDS)},
    )
    commit_or_raise(db, "Failed to create scope")
    db.refresh(scope)
    return scope


def update_scope(db: Session, scope: Scope, payload: ScopeUpdate) -> Scope:
    if scope.status == "archived":
        raise ConflictError(
            "Archived scope cannot be edited.",
            code="scope_archived",
        )

    update_data = payload.model_dump(exclude_unset=True)
    if not update_data:
        return scope

    new_starts_at = update_data.get("starts_at", scope.starts_at)
    new_expires_at = update_data.get("expires_at", scope.expires_at)

    if (
        new_starts_at is not None
        and new_expires_at is not None
        and new_expires_at <= new_starts_at
    ):
        raise BusinessValidationError(
            "expires_at must be later than starts_at",
            code="invalid_period",
        )

    before = snapshot_fields(scope, list(update_data.keys()))

    for field, value in update_data.items():
        setattr(scope, field, value)

    db.flush()
    after = snapshot_fields(scope, list(update_data.keys()))
    changes = diff_snapshots(before, after)

    if changes:
        case_id, project_id = _load_context(db, scope)
        audit_service.record_event(
            db,
            action="update",
            entity_type="scope",
            entity_id=scope.id,
            project_id=project_id,
            case_id=case_id,
            details={"changes": changes},
        )

    commit_or_raise(db, "Failed to update scope")
    db.refresh(scope)
    return scope


def change_scope_status(
    db: Session,
    scope: Scope,
    payload: ScopeStatusUpdate,
) -> Scope:
    new_status = payload.status
    now = utc_now()

    try:
        validate_status_transition(
            scope.status,
            new_status,
            expires_at=scope.expires_at,
            now=now,
        )
    except ValueError as exc:
        raise ConflictError(
            str(exc),
            code="invalid_status_transition",
            details={
                "current_status": scope.status,
                "effective_status": compute_effective_status(
                    scope.status, scope.expires_at, now
                ),
                "requested_status": new_status,
            },
        ) from exc

    if scope.status == new_status:
        return scope

    old_status = scope.status
    scope.status = new_status
    case_id, project_id = _load_context(db, scope)

    audit_service.record_event(
        db,
        action="status_change",
        entity_type="scope",
        entity_id=scope.id,
        project_id=project_id,
        case_id=case_id,
        details={"old_status": old_status, "new_status": new_status},
    )
    commit_or_raise(db, "Failed to change scope status")
    db.refresh(scope)
    return scope


def soft_delete_scope(db: Session, scope: Scope) -> None:
    now = utc_now()
    scope.deleted_at = now
    case_id, project_id = _load_context(db, scope)
    audit_service.record_event(
        db,
        action="soft_delete",
        entity_type="scope",
        entity_id=scope.id,
        project_id=project_id,
        case_id=case_id,
        details={"deleted_at": now.isoformat()},
    )
    commit_or_raise(db, "Failed to delete scope")


def restore_scope(db: Session, scope_id: UUID) -> Scope:
    scope = require_scope(db, scope_id, include_deleted=True)
    case = case_service.require_case(db, scope.case_id, include_deleted=True)
    project = db.get(Project, case.project_id)

    if case.deleted_at is not None or (project is not None and project.deleted_at is not None):
        raise ConflictError(
            "Cannot restore scope while its parent case or project is deleted. "
            "Restore the parent first.",
            code="parent_deleted",
        )

    if scope.deleted_at is None:
        return scope

    scope.deleted_at = None
    audit_service.record_event(
        db,
        action="restore",
        entity_type="scope",
        entity_id=scope.id,
        project_id=case.project_id,
        case_id=case.id,
    )
    commit_or_raise(db, "Failed to restore scope")
    db.refresh(scope)
    return scope


def check_scope(
    scope: Scope,
    *,
    tool_name: str | None = None,
    target_type: str | None = None,
    target_value: str | None = None,
) -> ScopeEvaluation:
    return evaluate_scope(
        status=scope.status,
        starts_at=scope.starts_at,
        expires_at=scope.expires_at,
        allowed_targets=scope.allowed_targets or [],
        excluded_targets=scope.excluded_targets or [],
        allowed_tools=scope.allowed_tools or [],
        tool_name=tool_name,
        target_type=target_type,
        target_value=target_value,
    )
