from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from backend.database.session import get_db
from backend.schemas.common import DeletedFilter
from backend.schemas.scope import (
    ScopeCreate,
    ScopeListResponse,
    ScopeResponse,
    ScopeStatusUpdate,
    ScopeUpdate,
)
from backend.schemas.target import (
    ScopeCheckRequest,
    ScopeCheckResponse,
    ScopeIssueResponse,
)
from backend.services import scope_service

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
    return scope_service.create_scope(db, case_id, payload)


@router.get(
    "/cases/{case_id}/scopes",
    response_model=ScopeListResponse,
)
def list_scopes(
    case_id: UUID,
    deleted: DeletedFilter = Query(default="exclude"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    items, total = scope_service.list_scopes(
        db,
        case_id,
        deleted=deleted,
        limit=limit,
        offset=offset,
    )
    return ScopeListResponse(
        items=items,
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
    include_deleted: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    return scope_service.require_scope(
        db, scope_id, include_deleted=include_deleted
    )


@router.put(
    "/scopes/{scope_id}",
    response_model=ScopeResponse,
)
@router.patch(
    "/scopes/{scope_id}",
    response_model=ScopeResponse,
    include_in_schema=False,
)
def update_scope(
    scope_id: UUID,
    payload: ScopeUpdate,
    db: Session = Depends(get_db),
):
    scope = scope_service.require_scope(db, scope_id)
    return scope_service.update_scope(db, scope, payload)


@router.patch(
    "/scopes/{scope_id}/status",
    response_model=ScopeResponse,
)
def change_scope_status(
    scope_id: UUID,
    payload: ScopeStatusUpdate,
    db: Session = Depends(get_db),
):
    scope = scope_service.require_scope(db, scope_id)
    return scope_service.change_scope_status(db, scope, payload)


@router.post(
    "/scopes/{scope_id}/check",
    response_model=ScopeCheckResponse,
)
def check_scope(
    scope_id: UUID,
    payload: ScopeCheckRequest,
    db: Session = Depends(get_db),
):
    """
    Dry-run check: explains whether a tool/target may run under this scope.
    Never launches collection.
    """
    scope = scope_service.require_scope(db, scope_id)
    target = payload.target
    evaluation = scope_service.check_scope(
        scope,
        tool_name=payload.tool_name,
        target_type=target.type if target else None,
        target_value=target.value if target else None,
    )
    return ScopeCheckResponse(
        scope_id=scope.id,
        allowed=evaluation.allowed,
        status=evaluation.status,
        effective_status=evaluation.effective_status,
        checked_at=evaluation.checked_at,
        reasons=[ScopeIssueResponse(**vars(r)) for r in evaluation.reasons],
        warnings=[ScopeIssueResponse(**vars(w)) for w in evaluation.warnings],
    )


@router.delete(
    "/scopes/{scope_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_scope(
    scope_id: UUID,
    db: Session = Depends(get_db),
):
    scope = scope_service.require_scope(db, scope_id)
    scope_service.soft_delete_scope(db, scope)


@router.post("/scopes/{scope_id}/restore", response_model=ScopeResponse)
def restore_scope(
    scope_id: UUID,
    db: Session = Depends(get_db),
):
    return scope_service.restore_scope(db, scope_id)
