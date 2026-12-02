from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

# Unit tests point at an unreachable database on purpose: /health and /version
# must work without a DB, and /ready must degrade safely.
UNREACHABLE_DB = "postgresql://kvl_user:s3cr3t-pass@127.0.0.1:1/kvl_unreachable"
os.environ.setdefault("APP_ENV", "test")
os.environ["DATABASE_URL"] = UNREACHABLE_DB
os.environ.setdefault("DATABASE_CONNECT_TIMEOUT_S", "1")
os.environ.setdefault("LOG_JSON", "true")


def _clear_caches() -> None:
    from app.core.config import get_settings
    from app.db import session

    get_settings.cache_clear()
    session.get_engine.cache_clear()
    session._session_factory.cache_clear()


@pytest.fixture(autouse=True)
def fresh_settings() -> Iterator[None]:
    _clear_caches()
    yield
    _clear_caches()


@pytest.fixture
def client() -> Iterator[TestClient]:
    from app.main import create_app

    with TestClient(create_app(), raise_server_exceptions=False) as c:
        yield c


@pytest.fixture
def test_database_url() -> str:
    url = os.environ.get("KVL_TEST_DATABASE_URL")
    if not url:
        pytest.skip("KVL_TEST_DATABASE_URL not set; database tests skipped")
    return url


# ---------------------------------------------------------------------------
# Database-backed fixtures for Phase 2 auth tests.
# ---------------------------------------------------------------------------

AUTH_TABLES = (  # dependency order for DELETE
    "voice_clone_recordings",
    "voice_clone_consents",
    "voice_clone_projects",
    "execution_event_log",
    "execution_control_requests",
    "call_attempts",
    "campaign_execution_jobs",
    "campaign_execution_runs",
    "execution_limits",
    "campaign_activity",
    "campaign_approvals",
    "campaign_versions",
    "campaign_audience_records",
    "campaign_audience_snapshots",
    "campaigns",
    "campaign_templates",
    "campaign_settings",
    "testing_suite_run_cases",
    "testing_suite_runs",
    "testing_suite_cases",
    "testing_suites",
    "testing_sessions",  # cascades turns, events, retrievals, evaluations, annotations
    "testing_scenario_versions",
    "testing_scenarios",
    "testing_settings",
    "voice_preview_jobs",
    "voice_favorites",
    "voice_studio_settings",
    "voice_profile_versions",
    "voice_profiles",
    "voice_catalog_entries",
    "voice_catalog_refreshes",
    "ai_agent_versions",
    "ai_agents",
    "voice_turns",
    "voice_session_events",
    "voice_sessions",
    "call_notes",
    "call_dispositions",
    "call_follow_ups",
    "dialer_favorites",
    "dialer_settings",
    "telephony_webhook_events",
    "telephony_call_events",
    "telephony_calls",
    "telephony_numbers",
    "telephony_providers",
    "telephony_secrets",
    "leads",  # cascades CRM child rows
    "lead_import_jobs",
    "lead_tags",
    "lead_custom_field_definitions",
    "tenant_audit_events",
    "tenant_invitations",
    "tenant_memberships",
    "user_sessions",
    "tenant_roles WHERE tenant_id IS NOT NULL",
    "tenants",
    "security_events",
    "user_roles",
    "auth_tokens",
    "users",
    "rate_limit_buckets",
)
TEST_CLIENT_IP = "203.0.113.10"
STRONG_PASSWORD = "correct-horse-battery-staple"


def _sqlalchemy_url(url: str) -> str:
    for p in ("postgresql+psycopg://", "postgresql://", "postgres://"):
        if url.startswith(p):
            return "postgresql+psycopg://" + url[len(p) :]
    return url


@pytest.fixture
def auth_env(test_database_url: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """Migrated, emptied test database + memory email backend."""
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text

    from app.services.email import MEMORY_OUTBOX

    monkeypatch.setenv("DATABASE_URL", test_database_url)
    monkeypatch.setenv("EMAIL_BACKEND", "memory")
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    monkeypatch.setenv("WEB_BASE_URL", "http://localhost:3000")
    monkeypatch.setenv("TELEPHONY_ENCRYPTION_KEYS", "dGVzdC1rZXktdGVzdC1rZXktdGVzdC1rZXktdGVzdDA=")
    _clear_caches()

    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    cfg.attributes["sqlalchemy_url"] = _sqlalchemy_url(test_database_url)
    command.upgrade(cfg, "head")
    engine = create_engine(_sqlalchemy_url(test_database_url))
    # Ordered DELETEs (not TRUNCATE ... CASCADE, which would follow FKs into seeded
    # catalog tables such as tenant_roles). Runs as the owner, so RLS does not apply.
    with engine.begin() as conn:
        for table in AUTH_TABLES:
            conn.execute(text(f"DELETE FROM {table}"))  # noqa: S608 - fixed, test-only names
    engine.dispose()
    MEMORY_OUTBOX.clear()
    yield test_database_url
    MEMORY_OUTBOX.clear()
    from app.db import session

    session.get_engine().dispose()


@pytest.fixture
def auth_client(auth_env: str) -> Iterator[TestClient]:
    from app.main import create_app

    with TestClient(
        create_app(), raise_server_exceptions=False, client=(TEST_CLIENT_IP, 50000)
    ) as c:
        yield c


@pytest.fixture
def db_session(auth_env: str) -> Iterator[object]:
    """Inspection/arrangement session as the database OWNER (bypasses RLS).

    Tests use it to observe and prepare state. The application under test always
    runs as the restricted `kvl_app` role (see test_tenant_isolation.py).
    """
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    engine = create_engine(_sqlalchemy_url(auth_env))
    with Session(engine, expire_on_commit=False) as s:
        yield s
    engine.dispose()
