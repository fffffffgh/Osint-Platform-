import uuid
from datetime import datetime
from typing import Any, TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database.base import Base, SoftDeleteMixin


if TYPE_CHECKING:
    from backend.models.project import Project
    from backend.models.scope import Scope


class Case(SoftDeleteMixin, Base):
    __tablename__ = "cases"

    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'active', 'archived')",
            name="ck_cases_status",
        ),
        Index(
            "ix_cases_status_created_at",
            "status",
            "created_at",
        ),
        Index(
            "ix_cases_project_id",
            "project_id",
        ),
        Index(
            "ix_cases_deleted_at",
            "deleted_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "projects.id",
            name="fk_cases_project_id_projects",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )

    project: Mapped["Project"] = relationship(
        "Project",
        back_populates="cases",
    )

    scopes: Mapped[list["Scope"]] = relationship(
        "Scope",
        back_populates="case",
        passive_deletes=True,
    )

    title: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="draft",
        server_default=text("'draft'"),
    )

    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
