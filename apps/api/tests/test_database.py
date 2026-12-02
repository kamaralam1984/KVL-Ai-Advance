"""Database + migration tests. Require KVL_TEST_DATABASE_URL pointing at a
disposable PostgreSQL database (CI provides one; locally use docker compose)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text

pytestmark = pytest.mark.db

API_ROOT = Path(__file__).resolve().parents[1]


def _to_sqlalchemy(url: str) -> str:
    for p in ("postgresql+psycopg://", "postgresql://", "postgres://"):
        if url.startswith(p):
            return "postgresql+psycopg://" + url[len(p) :]
    return url


@pytest.fixture
def alembic_cfg(test_database_url: str) -> Config:
    cfg = Config(str(API_ROOT / "alembic.ini"))
    cfg.attributes["sqlalchemy_url"] = _to_sqlalchemy(test_database_url)
    return cfg


@pytest.fixture
def clean_db(test_database_url: str, alembic_cfg: Config) -> Iterator[str]:
    engine = create_engine(_to_sqlalchemy(test_database_url))
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    engine.dispose()
    yield test_database_url
    command.downgrade(alembic_cfg, "base")


def test_migrations_upgrade_downgrade_upgrade(clean_db: str, alembic_cfg: Config) -> None:
    engine = create_engine(_to_sqlalchemy(clean_db))
    command.upgrade(alembic_cfg, "head")
    insp = inspect(engine)
    assert "app_metadata" in insp.get_table_names()
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "0022"
        marker = conn.execute(
            text("SELECT value FROM app_metadata WHERE key='schema_foundation'")
        ).scalar()
        assert marker["phase"] == 1

    command.downgrade(alembic_cfg, "base")
    tables_after_downgrade = inspect(engine).get_table_names()
    assert "app_metadata" not in tables_after_downgrade
    assert "users" not in tables_after_downgrade

    command.upgrade(alembic_cfg, "head")
    assert "app_metadata" in inspect(engine).get_table_names()
    engine.dispose()


def test_models_match_migrations(clean_db: str, alembic_cfg: Config) -> None:
    """Autogenerate must find no drift between ORM models and migrations."""
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from app.db import models  # noqa: F401
    from app.db.base import Base

    command.upgrade(alembic_cfg, "head")
    engine = create_engine(_to_sqlalchemy(clean_db))
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    engine.dispose()
    assert diff == []


def test_ready_ok_with_migrated_database(
    clean_db: str, alembic_cfg: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    command.upgrade(alembic_cfg, "head")
    monkeypatch.setenv("DATABASE_URL", clean_db)
    from app.core.config import get_settings
    from app.db import session
    from app.main import create_app

    get_settings.cache_clear()
    session.get_engine.cache_clear()
    with TestClient(create_app()) as c:
        r = c.get("/api/v1/ready")
    session.get_engine().dispose()
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ready"
    assert body["migration_revision"] == "0022"
    assert body["checks"][0]["latency_ms"] is not None
    isolation = next(c for c in body["checks"] if c["name"] == "database_isolation")
    assert isolation["status"] == "ok"  # API runs as kvl_app: RLS applies
