import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Index, String, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from backend.database.base import Base


class AuditEvent(Base):
    """
    Append-only audit log.

    project_id / case_id intentionally have no foreign keys so audit history
    survives even a future physical deletion of the referenced record.
    """

    __tablename__ = "audit_events"

    __table_args__ = (
        CheckConstraint(
            "entity_type IN ('project', 'case', 'scope')",
            name="ck_audit_events_entity_type",
        ),
        CheckConstraint(
            "action IN ("
            "'create', 'update', 'status_change', "
            "'soft_delete', 'restore', 'hard_delete'"
            ")",
            name="ck_audit_events_action",
        ),
        Index("ix_audit_events_entity", "entity_type", "entity_id"),
        Index("ix_audit_events_case_occurred_at", "case_id", "occurred_at"),
        Index("ix_audit_events_project_occurred_at", "project_id", "occurred_at"),
        Index("ix_audit_events_occurred_at", "occurred_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    actor: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        default="local_user",
        server_default=text("'local_user'"),
    )

    action: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )

    entity_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )

    entity_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
    )

    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
    )

    case_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
    )

    details: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
