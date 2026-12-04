from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from backend.database.session import get_db
from backend.schemas.case import (
    CaseCreate,
    CaseListResponse,
    CaseResponse,
    CaseUpdate,
)
from backend.schemas.common import DeletedFilter
from backend.services import case_service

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
    deleted: DeletedFilter = Query(default="exclude"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    items, total = case_service.list_cases(
        db,
        project_id=project_id,
        status_filter=status_filter,
        search=search,
        deleted=deleted,
        limit=limit,
        offset=offset,
    )
    return CaseListResponse(
        items=items,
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
    return case_service.create_case(db, payload)


@router.get("/{case_id}", response_model=CaseResponse)
def get_case(
    case_id: UUID,
    include_deleted: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    return case_service.require_case(db, case_id, include_deleted=include_deleted)


@router.put("/{case_id}", response_model=CaseResponse)
@router.patch("/{case_id}", response_model=CaseResponse, include_in_schema=False)
def update_case(
    case_id: UUID,
    payload: CaseUpdate,
    db: Session = Depends(get_db),
):
    case = case_service.require_case(db, case_id)
    return case_service.update_case(db, case, payload)


@router.delete(
    "/{case_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_case(
    case_id: UUID,
    db: Session = Depends(get_db),
):
    case = case_service.require_case(db, case_id)
    case_service.soft_delete_case(db, case)


@router.post("/{case_id}/restore", response_model=CaseResponse)
def restore_case(
    case_id: UUID,
    db: Session = Depends(get_db),
):
    return case_service.restore_case(db, case_id)
