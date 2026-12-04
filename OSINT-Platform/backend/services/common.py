import logging
from typing import Any, TypeVar

from fastapi.encoders import jsonable_encoder
from sqlalchemy import Select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.schemas.common import DeletedFilter
from backend.services.errors import ServiceError

logger = logging.getLogger(__name__)

ModelT = TypeVar("ModelT")


def commit_or_raise(db: Session, error_message: str) -> None:
    try:
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Database operation failed: %s", error_message)
        raise ServiceError(
            error_message,
            code="database_error",
        ) from exc
    except Exception:
        db.rollback()
        raise


def snapshot_fields(obj: Any, fields: list[str]) -> dict[str, Any]:
    return {field: jsonable_encoder(getattr(obj, field)) for field in fields}


def diff_snapshots(
    before: dict[str, Any],
    after: dict[str, Any],
) -> dict[str, Any]:
    return {
        field: {"old": before.get(field), "new": new_value}
        for field, new_value in after.items()
        if before.get(field) != new_value
    }


def apply_deleted_filter(
    query: Select,
    model: Any,
    deleted: DeletedFilter,
) -> Select:
    if deleted == "exclude":
        return query.where(model.deleted_at.is_(None))
    if deleted == "only":
        return query.where(model.deleted_at.is_not(None))
    return query
