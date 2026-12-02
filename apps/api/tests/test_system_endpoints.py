from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import UNREACHABLE_DB


def test_health_ok_without_database(client: TestClient) -> None:
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "service": "kvl-ai-call-api", "version": "development"}


def test_version_contract(client: TestClient) -> None:
    r = client.get("/api/v1/version")
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"service", "version", "commit", "build_time", "api_version", "environment"}
    assert body["api_version"] == "v1"
    assert body["environment"] == "test"


def test_ready_reports_unavailable_database_safely(client: TestClient) -> None:
    r = client.get("/api/v1/ready")
    assert r.status_code == 503
    body = r.json()
    assert body["status"] == "not_ready"
    db = next(c for c in body["checks"] if c["name"] == "database")
    assert db["status"] == "unavailable"
    # The failure detail is a classification, never the raw driver message.
    assert db["detail"] == "OperationalError"


def test_no_endpoint_leaks_database_credentials(client: TestClient) -> None:
    for path in ("/api/v1/health", "/api/v1/ready", "/api/v1/version"):
        text = client.get(path).text
        assert "s3cr3t-pass" not in text
        assert "kvl_user" not in text
        assert UNREACHABLE_DB not in text
        assert "127.0.0.1" not in text


def test_openapi_available_in_test_env(client: TestClient) -> None:
    assert client.get("/api/v1/openapi.json").status_code == 200
