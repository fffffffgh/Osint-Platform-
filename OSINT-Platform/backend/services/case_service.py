from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.core.scope_management import utc_now
from backend.models.case import Case
from backend.models.project import Project
from backend.schemas.case import CaseCreate, CaseUpdate
from backend.schemas.common import DeletedFilter
from backend.services import audit_service, project_service
from backend.services.common import (
    apply_deleted_filter,
    commit_or_raise,
    diff_snapshots,
    snapshot_fields,
)
from backend.services.errors import ConflictError, NotFoundError

AUDITED_FIELDS = [
    "project_id",
    "title",
    "description",
    "status",
    "metadata_json",
]


def _active_project_clause():
    return Case.project.has(Project.deleted_at.is_(None))


def list_cases(
    db: Session,
    *,
    project_id: UUID | None = None,
    status_filter: str | None = None,
    search: str | None = None,
    deleted: DeletedFilter = "exclude",
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[Case], int]:
    query = apply_deleted_filter(select(Case), Case, deleted)

    if deleted == "exclude":
        query = query.where(_active_project_clause())

    if project_id is not None:
        query = query.where(Case.project_id == project_id)

    if status_filter:
        query = query.where(Case.status == status_filter)

    if search:
        escaped = (
            search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        )
        query = query.where(Case.title.ilike(f"%{escaped}%", escape="\\"))

    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0

    items = list(
        db.scalars(
            query.order_by(Case.created_at.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return items, total


def get_case(
    db: Session,
    case_id: UUID,
    *,
    include_deleted: bool = False,
) -> Case | None:
    query = select(Case).where(Case.id == case_id)
    if not include_deleted:
        query = query.where(Case.deleted_at.is_(None), _active_project_clause())
    return db.scalar(query)


def require_case(
    db: Session,
    case_id: UUID,
    *,
    include_deleted: bool = False,
) -> Case:
    case = get_case(db, case_id, include_deleted=include_deleted)
    if case is None:
        raise NotFoundError("Case not found", code="case_not_found")
    return case


def create_case(db: Session, payload: CaseCreate) -> Case:
    project_service.require_project(db, payload.project_id)

    case = Case(**payload.model_dump())
    db.add(case)
    db.flush()

    audit_service.record_event(
        db,
        action="create",
        entity_type="case",
        entity_id=case.id,
        project_id=case.project_id,
        case_id=case.id,
        details={"attributes": snapshot_fields(case, AUDITED_FIELDS)},
    )
    commit_or_raise(db, "Failed to create case")
    db.refresh(case)
    return case


def update_case(db: Session, case: Case, payload: CaseUpdate) -> Case:
    update_data = payload.model_dump(exclude_unset=True)
    if not update_data:
        return case

    if "project_id" in update_data and update_data["project_id"] != case.project_id:
        project_service.require_project(db, update_data["project_id"])

    before = snapshot_fields(case, list(update_data.keys()))

    for field, value in update_data.items():
        setattr(case, field, value)

    db.flush()
    after = snapshot_fields(case, list(update_data.keys()))
    changes = diff_snapshots(before, after)

    if changes:
        audit_service.record_event(
            db,
            action="update",
            entity_type="case",
            entity_id=case.id,
            project_id=case.project_id,
            case_id=case.id,
            details={"changes": changes},
        )

    commit_or_raise(db, "Failed to update case")
    db.refresh(case)
    return case


def soft_delete_case(db: Session, case: Case) -> None:
    """
    Soft-delete a case. Its scopes stay intact and become hidden with the
    parent case; restoring the case makes them visible again unless a scope
    was individually soft-deleted earlier.
    """
    now = utc_now()
    case.deleted_at = now
    audit_service.record_event(
        db,
        action="soft_delete",
        entity_type="case",
        entity_id=case.id,
        project_id=case.project_id,
        case_id=case.id,
        details={"deleted_at": now.isoformat()},
    )
    commit_or_raise(db, "Failed to delete case")


def restore_case(db: Session, case_id: UUID) -> Case:
    case = require_case(db, case_id, include_deleted=True)
    project = project_service.require_project(
        db, case.project_id, include_deleted=True
    )
    if project.deleted_at is not None:
        raise ConflictError(
            "Cannot restore case while its project is deleted. "
            "Restore the project first.",
            code="parent_project_deleted",
        )

    if case.deleted_at is None:
        return case

    case.deleted_at = None
    audit_service.record_event(
        db,
        action="restore",
        entity_type="case",
        entity_id=case.id,
        project_id=case.project_id,
        case_id=case.id,
    )
    commit_or_raise(db, "Failed to restore case")
    db.refresh(case)
    return case
