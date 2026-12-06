"""Authentication tests for the MCP endpoint."""

from __future__ import annotations

import logging

import pytest
from starlette.testclient import TestClient

from app.auth.middleware import token_matches
from app.server import create_app
from tests.conftest import TEST_TOKEN, build_settings, mcp_session, run_server


@pytest.fixture
def protected_client() -> TestClient:
    app = create_app(build_settings(mcp_api_token=TEST_TOKEN))
    with TestClient(app) as client:
        yield client


@pytest.fixture
def open_client() -> TestClient:
    app = create_app(build_settings())
    with TestClient(app) as client:
        yield client


def _mcp_ping_request(client: TestClient, headers: dict[str, str] | None = None):
    """Send a minimal JSON-RPC request to the MCP endpoint."""
    return client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        headers={"Accept": "application/json, text/event-stream", **(headers or {})},
    )


def test_token_comparison_handles_different_lengths() -> None:
    assert token_matches(TEST_TOKEN, TEST_TOKEN) is True
    assert token_matches(TEST_TOKEN + "x", TEST_TOKEN) is False
    assert token_matches("", TEST_TOKEN) is False
    assert token_matches(None, TEST_TOKEN) is False


def test_health_is_public(protected_client: TestClient) -> None:
    response = protected_client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_missing_token_returns_401(protected_client: TestClient) -> None:
    response = _mcp_ping_request(protected_client)

    assert response.status_code == 401
    assert response.headers["www-authenticate"].lower().startswith("bearer")
    assert response.json()["error"] == "unauthorized"


def test_wrong_token_returns_401(protected_client: TestClient) -> None:
    response = _mcp_ping_request(
        protected_client, headers={"Authorization": "Bearer wrong-token-0000000000"}
    )

    assert response.status_code == 401


@pytest.mark.parametrize(
    "header",
    ["Basic abc", "Bearer", "Bearer ", "token " + TEST_TOKEN, TEST_TOKEN],
)
def test_malformed_authorization_returns_401(protected_client: TestClient, header: str) -> None:
    response = _mcp_ping_request(protected_client, headers={"Authorization": header})

    assert response.status_code == 401


def test_valid_token_reaches_mcp(protected_client: TestClient) -> None:
    response = _mcp_ping_request(
        protected_client, headers={"Authorization": f"Bearer {TEST_TOKEN}"}
    )

    assert response.status_code != 401
    assert response.status_code == 200


def test_authentication_can_be_disabled_for_development(open_client: TestClient) -> None:
    response = _mcp_ping_request(open_client)

    assert response.status_code != 401
    assert response.status_code == 200


async def test_mcp_client_connects_without_token_when_disabled() -> None:
    with run_server(create_app(build_settings())) as url:
        async with mcp_session(url) as session:
            result = await session.call_tool("ping", {"message": "no auth"})

    assert result.is_error is False
    assert result.structured_content is not None
    assert result.structured_content["message"] == "no auth"


def test_tokens_are_never_logged(
    protected_client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    protected_client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        headers={
            "Authorization": f"Bearer {TEST_TOKEN}",
            "Accept": "application/json, text/event-stream",
        },
    )
    protected_client.get("/health", headers={"Authorization": f"Bearer {TEST_TOKEN}"})

    assert TEST_TOKEN not in caplog.text
    assert "authorization" not in caplog.text.lower()


def test_unauthorized_requests_are_logged_without_token(
    protected_client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    _mcp_ping_request(protected_client, headers={"Authorization": "Bearer not-the-right-token"})

    assert "Rejected unauthorized MCP request" in caplog.text
    assert "not-the-right-token" not in caplog.text
