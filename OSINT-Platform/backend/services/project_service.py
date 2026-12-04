from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.core.scope_management import utc_now
from backend.models.case import Case
from backend.models.project import Project
from backend.schemas.common import DeletedFilter
from backend.schemas.project import ProjectCreate, ProjectUpdate
from backend.services import audit_service
from backend.services.common import (
    apply_deleted_filter,
    commit_or_raise,
    diff_snapshots,
    snapshot_fields,
)
from backend.services.errors import ConflictError, NotFoundError

AUDITED_FIELDS = ["name", "description", "settings_json", "categories"]


def get_projects(
    db: Session,
    limit: int = 20,
    offset: int = 0,
    deleted: DeletedFilter = "exclude",
) -> tuple[list[Project], int]:
    query = apply_deleted_filter(select(Project), Project, deleted)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0

    items = list(
        db.scalars(
            query.order_by(Project.created_at.desc())
            .offset(offset)
            .limit(limit)
        ).all()
    )
    return items, total


def get_project(
    db: Session,
    project_id: UUID,
    *,
    include_deleted: bool = False,
) -> Project | None:
    project = db.get(Project, project_id)
    if project is None:
        return None
    if not include_deleted and project.deleted_at is not None:
        return None
    return project


def require_project(
    db: Session,
    project_id: UUID,
    *,
    include_deleted: bool = False,
) -> Project:
    project = get_project(db, project_id, include_deleted=include_deleted)
    if project is None:
        raise NotFoundError("Project not found", code="project_not_found")
    return project


def create_project(
    db: Session,
    payload: ProjectCreate,
) -> Project:
    project = Project(**payload.model_dump())
    db.add(project)
    db.flush()

    audit_service.record_event(
        db,
        action="create",
        entity_type="project",
        entity_id=project.id,
        project_id=project.id,
        details={"attributes": snapshot_fields(project, AUDITED_FIELDS)},
    )
    commit_or_raise(db, "Failed to create project")
    db.refresh(project)
    return project


def update_project(
    db: Session,
    project: Project,
    payload: ProjectUpdate,
) -> Project:
    update_data = payload.model_dump(exclude_unset=True)
    if not update_data:
        return project

    before = snapshot_fields(project, list(update_data.keys()))

    for field, value in update_data.items():
        setattr(project, field, value)

    db.flush()
    after = snapshot_fields(project, list(update_data.keys()))
    changes = diff_snapshots(before, after)

    if changes:
        audit_service.record_event(
            db,
            action="update",
            entity_type="project",
            entity_id=project.id,
            project_id=project.id,
            details={"changes": changes},
        )

    commit_or_raise(db, "Failed to update project")
    db.refresh(project)
    return project


def soft_delete_project(db: Session, project: Project) -> None:
    active_cases = db.scalar(
        select(func.count())
        .select_from(Case)
        .where(Case.project_id == project.id, Case.deleted_at.is_(None))
    ) or 0

    if active_cases > 0:
        raise ConflictError(
            f"Project has {active_cases} active case(s). "
            "Delete or move them to another project before deleting this project.",
            code="project_has_active_cases",
            details={"active_cases": active_cases},
        )

    now = utc_now()
    project.deleted_at = now
    audit_service.record_event(
        db,
        action="soft_delete",
        entity_type="project",
        entity_id=project.id,
        project_id=project.id,
        details={"deleted_at": now.isoformat()},
    )
    commit_or_raise(db, "Failed to delete project")


def restore_project(db: Session, project_id: UUID) -> Project:
    project = require_project(db, project_id, include_deleted=True)
    if project.deleted_at is None:
        return project

    project.deleted_at = None
    audit_service.record_event(
        db,
        action="restore",
        entity_type="project",
        entity_id=project.id,
        project_id=project.id,
    )
    commit_or_raise(db, "Failed to restore project")
    db.refresh(project)
    return project
