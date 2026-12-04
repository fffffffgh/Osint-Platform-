import os
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

PROJECT_DIR = Path(__file__).resolve().parent.parent


def _to_psycopg_url(url: str) -> str:
    if url.startswith("postgresql+psycopg://"):
        return url
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


@pytest.fixture(scope="session")
def monkeypatch_session():
    from _pytest.monkeypatch import MonkeyPatch

    mp = MonkeyPatch()
    yield mp
    mp.undo()


@pytest.fixture(scope="session")
def database_url(tmp_path_factory):
    """
    Use TEST_DATABASE_URL if provided (recommended on Windows against a
    disposable database), otherwise spin up a temporary real PostgreSQL via
    pgserver where available.
    """
    external = os.environ.get("TEST_DATABASE_URL")
    if external:
        yield _to_psycopg_url(external)
        return

    try:
        import pgserver
    except ImportError:
        pytest.skip(
            "DB integration tests require TEST_DATABASE_URL or pgserver "
            "(pip install -r requirements-dev.txt)"
        )
        return

    pg_dir = tmp_path_factory.mktemp("pgdata")
    server = pgserver.get_server(str(pg_dir))
    try:
        yield _to_psycopg_url(server.get_uri())
    finally:
        server.cleanup()


@pytest.fixture(scope="session")
def migrated_db(database_url, monkeypatch_session):
    monkeypatch_session.setenv("DATABASE_URL", database_url)
    monkeypatch_session.setenv("DEBUG", "false")

    from backend.config import settings
    import backend.database.engine as engine_module
    import backend.database.session as session_module

    # Mutate the shared singleton in place so modules that imported `settings`
    # directly (including alembic/env.py) all see the test database URL.
    monkeypatch_session.setattr(settings, "database_url", database_url)
    monkeypatch_session.setattr(settings, "debug", False)

    test_engine = create_engine(
        database_url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 5},
    )
    engine_module.engine.dispose()
    engine_module.engine = test_engine
    session_module.SessionLocal.configure(bind=test_engine)

    from alembic import command
    from alembic.config import Config

    cfg = Config(str(PROJECT_DIR / "alembic.ini"))
    cfg.set_main_option("prepend_sys_path", str(PROJECT_DIR))
    command.upgrade(cfg, "head")

    yield database_url

    test_engine.dispose()


@pytest.fixture()
def client(migrated_db):
    from fastapi.testclient import TestClient

    from backend.app import app
    from backend.database.session import SessionLocal

    with SessionLocal() as session:
        session.execute(
            text(
                "TRUNCATE TABLE audit_events, scopes, cases, projects "
                "RESTART IDENTITY CASCADE"
            )
        )
        session.commit()

    with TestClient(app) as test_client:
        yield test_client
