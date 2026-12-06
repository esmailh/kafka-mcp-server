"""End-to-end MCP protocol tests over Streamable HTTP."""

from __future__ import annotations

import asyncio
import importlib.metadata
from datetime import UTC, datetime

import pytest
from httpx2 import AsyncClient

from app.server import create_app
from tests.conftest import TEST_TOKEN, build_settings, mcp_session, run_server

pytestmark = pytest.mark.asyncio


@pytest.fixture(scope="module")
def live_url():
    app = create_app(build_settings(mcp_api_token=TEST_TOKEN))
    with run_server(app) as url:
        yield url


async def test_initialize_returns_server_identity(live_url: str) -> None:
    async with mcp_session(live_url, TEST_TOKEN) as session:
        assert session.server_info is not None
        assert session.server_info.name == "kafka-mcp-server"
        assert session.server_info.version == "0.1.0"
        assert session.protocol_version


async def test_all_tools_are_registered(live_url: str) -> None:
    async with mcp_session(live_url, TEST_TOKEN) as session:
        tools = (await session.list_tools()).tools

    by_name = {tool.name: tool for tool in tools}
    assert set(by_name) == {"ping", "server_info", "health_check"}
    for tool in tools:
        assert tool.description
        assert tool.input_schema is not None
        assert tool.output_schema is not None


async def test_ping_echoes_the_message(live_url: str) -> None:
    async with mcp_session(live_url, TEST_TOKEN) as session:
        result = await session.call_tool("ping", {"message": "hello mcp"})

    assert result.is_error is False
    assert result.structured_content is not None
    assert result.structured_content["success"] is True
    assert result.structured_content["message"] == "hello mcp"
    datetime.fromisoformat(result.structured_content["server_time"])
    assert result.structured_content["server_time"].endswith("Z")


async def test_ping_without_message(live_url: str) -> None:
    async with mcp_session(live_url, TEST_TOKEN) as session:
        result = await session.call_tool("ping", {})

    assert result.structured_content["message"] is None


async def test_server_info_reports_runtime_details(live_url: str) -> None:
    async with mcp_session(live_url, TEST_TOKEN) as session:
        result = await session.call_tool("server_info", {})

    info = result.structured_content
    assert info is not None
    assert info["name"] == "kafka-mcp-server"
    assert info["version"] == "0.1.0"
    assert info["python_version"].startswith("3.")
    assert info["mcp_sdk_version"] == importlib.metadata.version("mcp")
    assert info["environment"] == "development"
    timestamp = datetime.fromisoformat(info["timestamp"])
    assert timestamp.tzinfo is not None
    assert abs((datetime.now(UTC) - timestamp).total_seconds()) < 60


async def test_health_check_tool(live_url: str) -> None:
    async with mcp_session(live_url, TEST_TOKEN) as session:
        result = await session.call_tool("health_check", {})

    health = result.structured_content
    assert health is not None
    assert health["healthy"] is True
    assert health["status"] == "ok"
    assert health["version"] == "0.1.0"
    assert health["uptime_seconds"] >= 0


async def test_multiple_clients_can_connect_concurrently(live_url: str) -> None:
    async def call_ping(message: str) -> str | None:
        async with mcp_session(live_url, TEST_TOKEN) as session:
            result = await session.call_tool("ping", {"message": message})
            assert result.structured_content is not None
            return result.structured_content["message"]

    messages = await asyncio.gather(*(call_ping(f"client-{i}") for i in range(3)))

    assert messages == ["client-0", "client-1", "client-2"]


async def test_tool_errors_do_not_leak_internals(live_url: str) -> None:
    async with mcp_session(live_url, TEST_TOKEN) as session:
        unknown = await session.call_tool("does_not_exist", {})
        bad_input = await session.call_tool("ping", {"message": ["not", "a", "string"]})

    for result in (unknown, bad_input):
        assert result.is_error is True
        text = " ".join(block.text for block in result.content if block.type == "text")
        assert text == "Tool execution failed. Please check the input and try again."
        assert "validation error" not in text
        assert "pydantic" not in text


async def test_missing_token_is_rejected(live_url: str) -> None:
    async with AsyncClient(timeout=10) as client:
        response = await client.post(
            f"{live_url}/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
            headers={"Accept": "application/json, text/event-stream"},
        )

    assert response.status_code == 401


async def test_malformed_json_is_rejected_without_traceback(live_url: str) -> None:
    async with AsyncClient(timeout=10) as client:
        response = await client.post(
            f"{live_url}/mcp",
            content=b"{this is not json",
            headers={
                "Authorization": f"Bearer {TEST_TOKEN}",
                "Accept": "application/json, text/event-stream",
                "Content-Type": "application/json",
            },
        )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == -32700
    assert "Traceback" not in response.text
    assert "site-packages" not in response.text
