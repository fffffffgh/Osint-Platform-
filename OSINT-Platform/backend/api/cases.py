
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.database.session import get_db
from backend.models import Case
from backend.schemas.case import (
    CaseCreate,
    CaseListResponse,
    CaseResponse,
    CaseUpdate,
)
from backend.services import project_service


router = APIRouter(
    prefix="/cases",
    tags=["Cases"],
)


@router.get("", response_model=CaseListResponse)
def list_cases(
    project_id: UUID | None = Query(default=None),
    status_filter: str | None = Query(
        default=None,
        alias="status",
        pattern="^(draft|active|archived)$",
    ),
    search: str | None = Query(default=None, min_length=1, max_length=200),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    query = select(Case)

    if project_id is not None:
        query = query.where(Case.project_id == project_id)

    if status_filter:
        query = query.where(Case.status == status_filter)

    if search:
        query = query.where(Case.title.ilike(f"%{search}%"))

    count_query = select(func.count()).select_from(query.subquery())
    total = db.scalar(count_query) or 0

    query = (
        query
        .order_by(Case.created_at.desc())
        .limit(limit)
        .offset(offset)
    )

    cases = db.scalars(query).all()

    return CaseListResponse(
        items=cases,
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "",
    response_model=CaseResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_case(
    payload: CaseCreate,
    db: Session = Depends(get_db),
):
    project = project_service.get_project(db, payload.project_id)

    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found",
        )

    case = Case(**payload.model_dump())

    db.add(case)
    db.commit()
    db.refresh(case)

    return case


@router.get("/{case_id}", response_model=CaseResponse)
def get_case(
    case_id: UUID,
    db: Session = Depends(get_db),
):
    case = db.get(Case, case_id)

    if case is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Case not found",
        )

    return case


@router.put("/{case_id}", response_model=CaseResponse)
def update_case(
    case_id: UUID,
    payload: CaseUpdate,
    db: Session = Depends(get_db),
):
    case = db.get(Case, case_id)

    if case is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Case not found",
        )

    update_data = payload.model_dump(exclude_unset=True)

    if "project_id" in update_data:
        project = project_service.get_project(db, update_data["project_id"])

        if project is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Project not found",
            )

    for field, value in update_data.items():
        setattr(case, field, value)

    db.commit()
    db.refresh(case)

    return case


@router.delete(
    "/{case_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_case(
    case_id: UUID,
    db: Session = Depends(get_db),
):
    case = db.get(Case, case_id)

    if case is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Case not found",
        )

    db.delete(case)
    db.commit()
