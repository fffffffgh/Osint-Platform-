
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models.project import Project
from backend.schemas.project import ProjectCreate, ProjectUpdate


def get_projects(
    db: Session,
    limit: int = 20,
    offset: int = 0,
) -> list[Project]:
    statement = (
        select(Project)
        .order_by(Project.created_at.desc())
        .offset(offset)
        .limit(limit)
    )

    return list(db.scalars(statement).all())


def get_project(
    db: Session,
    project_id: UUID,
) -> Project | None:
    return db.get(Project, project_id)


def create_project(
    db: Session,
    payload: ProjectCreate,
) -> Project:
    project = Project(**payload.model_dump())

    db.add(project)
    db.commit()
    db.refresh(project)

    return project


def update_project(
    db: Session,
    project: Project,
    payload: ProjectUpdate,
) -> Project:
    update_data = payload.model_dump(exclude_unset=True)

    for field, value in update_data.items():
        setattr(project, field, value)

    db.commit()
    db.refresh(project)

    return project
