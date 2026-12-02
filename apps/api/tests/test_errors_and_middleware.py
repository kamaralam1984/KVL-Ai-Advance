from __future__ import annotations

import logging

import pytest
from fastapi import FastAPI, Query
from fastapi.testclient import TestClient

from app.core.errors import NotFoundError


@pytest.fixture
def app_with_test_routes() -> FastAPI:
    from app.main import create_app

    app = create_app()

    @app.get("/_test/boom")
    def boom() -> None:
        raise RuntimeError("internal detail: password=hunter2")

    @app.get("/_test/missing")
    def missing() -> None:
        raise NotFoundError("Thing not found")

    @app.get("/_test/validate")
    def validate(n: int = Query(...)) -> dict[str, int]:
        return {"n": n}

    return app


@pytest.fixture
def tclient(app_with_test_routes: FastAPI) -> TestClient:
    return TestClient(app_with_test_routes, raise_server_exceptions=False)


def _assert_error_shape(body: dict[str, object], code: str) -> None:
    assert set(body) == {"error"}
    err = body["error"]
    assert isinstance(err, dict)
    assert err["code"] == code
    assert isinstance(err["message"], str)
    assert isinstance(err["request_id"], str) and err["request_id"]


def test_unknown_route_uses_error_schema(client: TestClient) -> None:
    r = client.get("/api/v1/does-not-exist")
    assert r.status_code == 404
    _assert_error_shape(r.json(), "not_found")


def test_app_error(tclient: TestClient) -> None:
    r = tclient.get("/_test/missing")
    assert r.status_code == 404
    _assert_error_shape(r.json(), "not_found")
    assert r.json()["error"]["message"] == "Thing not found"


def test_validation_error(tclient: TestClient) -> None:
    r = tclient.get("/_test/validate", params={"n": "abc"})
    assert r.status_code == 422
    _assert_error_shape(r.json(), "validation_error")
    assert r.json()["error"]["details"][0]["loc"] == ["query", "n"]


def test_unhandled_error_is_safe_and_correlated(
    tclient: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.ERROR, logger="kvl.request"):
        r = tclient.get("/_test/boom")
    assert r.status_code == 500
    body = r.json()
    _assert_error_shape(body, "internal_error")
    assert "hunter2" not in r.text and "RuntimeError" not in r.text
    assert body["error"]["request_id"] == r.headers["x-request-id"]
    assert any(rec.getMessage() == "unhandled_exception" for rec in caplog.records)


def test_request_id_generated_and_echoed(client: TestClient) -> None:
    r = client.get("/api/v1/health")
    assert len(r.headers["x-request-id"]) == 32


def test_wellformed_inbound_request_id_is_reused(client: TestClient) -> None:
    r = client.get("/api/v1/health", headers={"X-Request-ID": "trace-abc-12345"})
    assert r.headers["x-request-id"] == "trace-abc-12345"


def test_malformed_inbound_request_id_is_replaced(client: TestClient) -> None:
    r = client.get("/api/v1/health", headers={"X-Request-ID": "bad id\nwith newline"})
    assert r.headers["x-request-id"] != "bad id\nwith newline"
    assert len(r.headers["x-request-id"]) == 32


def test_cors_allows_configured_origin_only(client: TestClient) -> None:
    ok = client.options(
        "/api/v1/health",
        headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET"},
    )
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:3000"
    bad = client.options(
        "/api/v1/health",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
    )
    assert "access-control-allow-origin" not in bad.headers
