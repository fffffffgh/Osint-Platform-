import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

PROJECT_DIR = Path(__file__).resolve().parent.parent


def test_models_match_head_migration(migrated_db):
    cfg = Config(str(PROJECT_DIR / "alembic.ini"))
    cfg.set_main_option("prepend_sys_path", str(PROJECT_DIR))
    # Raises CommandError if models and migrated DB schema diverge.
    command.check(cfg)


def test_upgrade_preserves_pre_existing_rows(tmp_path, monkeypatch):
    """
    Simulate an existing installation at a8c31f6d92b4 with user data, upgrade
    to head, and verify nothing is lost and soft delete defaults to active.
    """
    pgserver = pytest.importorskip("pgserver")

    from backend.config import settings

    server = pgserver.get_server(str(tmp_path / "pg"))
    try:
        url = server.get_uri().replace(
            "postgresql://", "postgresql+psycopg://", 1
        )
        monkeypatch.setattr(settings, "database_url", url)

        cfg = Config(str(PROJECT_DIR / "alembic.ini"))
        cfg.set_main_option("prepend_sys_path", str(PROJECT_DIR))

        command.upgrade(cfg, "a8c31f6d92b4")

        engine = create_engine(url)
        project_id = uuid.uuid4()
        case_id = uuid.uuid4()
        scope_id = uuid.uuid4()

        with engine.begin() as conn:
            conn.execute(
                text("INSERT INTO projects (id, name) VALUES (:id, 'Existing')"),
                {"id": project_id},
            )
            conn.execute(
                text(
                    "INSERT INTO cases (id, project_id, title) "
                    "VALUES (:id, :pid, 'Existing Case')"
                ),
                {"id": case_id, "pid": project_id},
            )
            conn.execute(
                text(
                    "INSERT INTO scopes (id, case_id, name, allowed_targets) "
                    "VALUES (:id, :cid, 'Legacy Scope', "
                    "'[{\"any\": \"shape\"}]'::jsonb)"
                ),
                {"id": scope_id, "cid": case_id},
            )

        command.upgrade(cfg, "head")

        with engine.connect() as conn:
            assert conn.scalar(
                text("SELECT deleted_at FROM projects WHERE id = :id"),
                {"id": project_id},
            ) is None
            assert conn.scalar(
                text("SELECT deleted_at FROM cases WHERE id = :id"),
                {"id": case_id},
            ) is None
            rules = conn.scalar(
                text("SELECT allowed_targets FROM scopes WHERE id = :id"),
                {"id": scope_id},
            )
            assert rules == [{"any": "shape"}]
            assert conn.scalar(text("SELECT count(*) FROM audit_events")) == 0

        engine.dispose()
    finally:
        server.cleanup()
