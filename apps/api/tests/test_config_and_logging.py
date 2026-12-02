from __future__ import annotations

import json
import logging

import pytest
from pydantic import ValidationError

from app.core.config import Environment, Settings
from app.core.logging import REDACTED, JsonFormatter, redact, request_id_var

DB = "postgresql://u:p@localhost:5432/db"


def test_database_url_required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # type: ignore[call-arg]


def test_non_postgres_url_rejected() -> None:
    with pytest.raises(ValidationError, match="PostgreSQL"):
        Settings(database_url="mysql://u:p@h/db", _env_file=None)  # type: ignore[arg-type,call-arg]


def test_invalid_environment_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(database_url=DB, app_env="prod", _env_file=None)  # type: ignore[arg-type,call-arg]


def test_production_rejects_wildcard_and_http_cors() -> None:
    with pytest.raises(ValidationError, match="Wildcard"):
        Settings(database_url=DB, app_env="production", cors_origins="*", _env_file=None)  # type: ignore[arg-type,call-arg]
    with pytest.raises(ValidationError, match="https"):
        Settings(
            database_url=DB,
            app_env="staging",
            cors_origins="http://x.example",
            _env_file=None,  # type: ignore[arg-type,call-arg]
        )


def test_cors_origins_parsed_from_csv() -> None:
    s = Settings(database_url=DB, cors_origins="http://a:3000/, http://b:3000", _env_file=None)  # type: ignore[arg-type,call-arg]
    assert s.cors_origins == ["http://a:3000", "http://b:3000"]


def test_docs_disabled_outside_dev_and_test() -> None:
    s = Settings(
        database_url=DB,
        app_env="production",
        cors_origins="https://app.example",
        session_cookie_secure=True,
        web_base_url="https://app.example",
        smtp_security="starttls",
        telephony_encryption_keys="dGVzdC1rZXktdGVzdC1rZXktdGVzdC1rZXktdGVzdDA=",
        mfa_encryption_keys="dGVzdC1rZXktdGVzdC1rZXktdGVzdC1rZXktdGVzdDA=",
        public_api_base_url="https://api.example.com",
        _env_file=None,  # type: ignore[arg-type,call-arg]
    )
    assert s.app_env is Environment.PRODUCTION
    assert s.docs_enabled is False


def test_sqlalchemy_url_normalised_and_secret_hidden() -> None:
    s = Settings(database_url="postgres://u:topsecret@h:5432/db", _env_file=None)  # type: ignore[arg-type,call-arg]
    assert s.sqlalchemy_url == "postgresql+psycopg://u:topsecret@h:5432/db"
    assert "topsecret" not in repr(s)
    assert "topsecret" not in str(s.model_dump())


def test_redact_nested() -> None:
    data = {"user": "a", "password": "x", "nested": {"api_key": "k", "items": [{"token": "t"}]}}
    assert redact(data) == {
        "user": "a",
        "password": REDACTED,
        "nested": {"api_key": REDACTED, "items": [{"token": REDACTED}]},
    }


def test_json_formatter_structure_and_redaction() -> None:
    record = logging.LogRecord(
        "kvl.test", logging.INFO, __file__, 1, "something_happened", None, None
    )
    record.authorization = "Bearer abc"
    record.lead_count = 3
    token = request_id_var.set("req-12345678")
    try:
        out = json.loads(JsonFormatter("svc").format(record))
    finally:
        request_id_var.reset(token)
    assert out["service"] == "svc"
    assert out["level"] == "INFO"
    assert out["event"] == "something_happened"
    assert out["request_id"] == "req-12345678"
    assert out["authorization"] == REDACTED
    assert out["lead_count"] == 3
    assert "timestamp" in out
