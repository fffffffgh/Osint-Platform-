"""add soft delete and audit events

Revision ID: b7f2a9c41d05
Revises: a8c31f6d92b4
Create Date: 2026-12-04 12:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "b7f2a9c41d05"
down_revision: Union[str, Sequence[str], None] = "a8c31f6d92b4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


TABLES_WITH_SOFT_DELETE = ("projects", "cases", "scopes")


def upgrade() -> None:
    for table in TABLES_WITH_SOFT_DELETE:
        op.add_column(
            table,
            sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index(
            f"ix_{table}_deleted_at",
            table,
            ["deleted_at"],
            unique=False,
        )

    op.create_table(
        "audit_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "actor",
            sa.String(length=100),
            server_default=sa.text("'local_user'"),
            nullable=False,
        ),
        sa.Column("action", sa.String(length=50), nullable=False),
        sa.Column("entity_type", sa.String(length=50), nullable=False),
        sa.Column("entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("case_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "entity_type IN ('project', 'case', 'scope')",
            name="ck_audit_events_entity_type",
        ),
        sa.CheckConstraint(
            "action IN ("
            "'create', 'update', 'status_change', "
            "'soft_delete', 'restore', 'hard_delete'"
            ")",
            name="ck_audit_events_action",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_audit_events_entity",
        "audit_events",
        ["entity_type", "entity_id"],
        unique=False,
    )
    op.create_index(
        "ix_audit_events_case_occurred_at",
        "audit_events",
        ["case_id", "occurred_at"],
        unique=False,
    )
    op.create_index(
        "ix_audit_events_project_occurred_at",
        "audit_events",
        ["project_id", "occurred_at"],
        unique=False,
    )
    op.create_index(
        "ix_audit_events_occurred_at",
        "audit_events",
        ["occurred_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_audit_events_occurred_at", table_name="audit_events")
    op.drop_index("ix_audit_events_project_occurred_at", table_name="audit_events")
    op.drop_index("ix_audit_events_case_occurred_at", table_name="audit_events")
    op.drop_index("ix_audit_events_entity", table_name="audit_events")
    op.drop_table("audit_events")

    for table in reversed(TABLES_WITH_SOFT_DELETE):
        op.drop_index(f"ix_{table}_deleted_at", table_name=table)
        op.drop_column(table, "deleted_at")
