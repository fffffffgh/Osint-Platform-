
"""add projects and link cases

Revision ID: a8c31f6d92b4
Revises: f117e822af90
"""

import uuid

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "a8c31f6d92b4"
down_revision = "f117e822af90"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Создаём таблицу проектов.
    op.create_table(
        "projects",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
        ),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "settings_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "categories",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )

    op.create_index(
        "ix_projects_created_at",
        "projects",
        ["created_at"],
    )

    # 2. Временно разрешаем NULL для существующих Cases.
    op.add_column(
        "cases",
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
    )

    # 3. Создаём проект по умолчанию.
    default_project_id = uuid.uuid4()

    connection = op.get_bind()
    connection.execute(
        sa.text(
            """
            INSERT INTO projects (id, name)
            VALUES (:project_id, :name)
            """
        ),
        {
            "project_id": default_project_id,
            "name": "Default Project",
        },
    )

    # 4. Привязываем все существующие Cases к проекту.
    connection.execute(
        sa.text(
            """
            UPDATE cases
            SET project_id = :project_id
            WHERE project_id IS NULL
            """
        ),
        {"project_id": default_project_id},
    )

    # 5. Добавляем внешний ключ.
    op.create_foreign_key(
        "fk_cases_project_id_projects",
        "cases",
        "projects",
        ["project_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    # 6. Теперь project_id обязателен.
    op.alter_column(
        "cases",
        "project_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=False,
    )

    op.create_index(
        "ix_cases_project_id",
        "cases",
        ["project_id"],
    )


def downgrade() -> None:
    # Внимание: downgrade удаляет проекты и связи Cases с проектами.
    op.drop_index("ix_cases_project_id", table_name="cases")

    op.drop_constraint(
        "fk_cases_project_id_projects",
        "cases",
        type_="foreignkey",
    )

    op.drop_column("cases", "project_id")

    op.drop_index(
        "ix_projects_created_at",
        table_name="projects",
    )

    op.drop_table("projects")
