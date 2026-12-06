"""HTTP health endpoint tests."""

from __future__ import annotations

from datetime import datetime

from starlette.testclient import TestClient

from app.server import create_app
from tests.conftest import TEST_TOKEN, build_settings


def test_health_endpoint_returns_expected_payload() -> None:
    app = create_app(build_settings(environment="staging", app_version="9.9.9"))
    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.headers["cache-control"] == "no-store"
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["service"] == "kafka-mcp-server"
    assert payload["version"] == "9.9.9"
    assert payload["uptime_seconds"] >= 0
    datetime.fromisoformat(payload["timestamp"])


def test_health_endpoint_does_not_require_auth() -> None:
    app = create_app(build_settings(mcp_api_token=TEST_TOKEN))
    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200


def test_requests_receive_a_request_id_header() -> None:
    with TestClient(create_app(build_settings())) as client:
        first = client.get("/health")
        second = client.get("/health")

    assert first.headers["x-request-id"]
    assert len(first.headers["x-request-id"]) == 16
    assert first.headers["x-request-id"] != second.headers["x-request-id"]
