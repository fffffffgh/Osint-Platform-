
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.database.session import get_db
from backend.models import Case, Scope
from backend.schemas.scope import (
    ScopeCreate,
    ScopeListResponse,
    ScopeResponse,
    ScopeUpdate,
)

router = APIRouter(tags=["Scopes"])


@router.post(
    "/cases/{case_id}/scopes",
    response_model=ScopeResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_scope(
    case_id: UUID,
    payload: ScopeCreate,
    db: Session = Depends(get_db),
):
    case = db.get(Case, case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="Case not found")

    scope = Scope(case_id=case_id, **payload.model_dump())

    try:
        db.add(scope)
        db.commit()
        db.refresh(scope)
        return scope
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Failed to create scope",
        )


@router.get(
    "/cases/{case_id}/scopes",
    response_model=ScopeListResponse,
)
def list_scopes(
    case_id: UUID,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    case = db.get(Case, case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="Case not found")

    base_query = select(Scope).where(Scope.case_id == case_id)

    total = db.scalar(
        select(func.count()).select_from(base_query.subquery())
    ) or 0

    scopes = db.scalars(
        base_query
        .order_by(Scope.created_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()

    return ScopeListResponse(
        items=scopes,
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/scopes/{scope_id}",
    response_model=ScopeResponse,
)
def get_scope(
    scope_id: UUID,
    db: Session = Depends(get_db),
):
    scope = db.get(Scope, scope_id)

    if scope is None:
        raise HTTPException(status_code=404, detail="Scope not found")

    return scope


@router.put(
    "/scopes/{scope_id}",
    response_model=ScopeResponse,
)
def update_scope(
    scope_id: UUID,
    payload: ScopeUpdate,
    db: Session = Depends(get_db),
):
    scope = db.get(Scope, scope_id)

    if scope is None:
        raise HTTPException(status_code=404, detail="Scope not found")

    update_data = payload.model_dump(exclude_unset=True)

    new_starts_at = update_data.get("starts_at", scope.starts_at)
    new_expires_at = update_data.get("expires_at", scope.expires_at)

    if (
        new_starts_at is not None
        and new_expires_at is not None
        and new_expires_at <= new_starts_at
    ):
        raise HTTPException(
            status_code=422,
            detail="expires_at must be later than starts_at",
        )

    for field, value in update_data.items():
        setattr(scope, field, value)

    try:
        db.commit()
        db.refresh(scope)
        return scope
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Failed to update scope",
        )


@router.delete(
    "/scopes/{scope_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_scope(
    scope_id: UUID,
    db: Session = Depends(get_db),
):
    scope = db.get(Scope, scope_id)

    if scope is None:
        raise HTTPException(status_code=404, detail="Scope not found")

    try:
        db.delete(scope)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Failed to delete scope",
        )
