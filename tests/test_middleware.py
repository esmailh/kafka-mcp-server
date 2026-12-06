"""Tests for MCP error sanitization middleware."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from mcp.shared.exceptions import MCPError

from app.core.middleware import INTERNAL_ERROR_MESSAGE, SanitizeErrorsMiddleware


def _context(method: str, params: dict[str, object] | None = None) -> SimpleNamespace:
    return SimpleNamespace(method=method, params=params)


async def test_tool_errors_are_replaced() -> None:
    async def call_next(_ctx: object) -> dict[str, object]:
        return {"content": [{"type": "text", "text": "secret details"}], "isError": True}

    result = await SanitizeErrorsMiddleware()(_context("tools/call", {"name": "ping"}), call_next)

    assert result == {
        "content": [
            {"type": "text", "text": "Tool execution failed. Please check the input and try again."}
        ],
        "isError": True,
    }


async def test_successful_results_pass_through() -> None:
    expected = {"content": [{"type": "text", "text": "ok"}], "isError": False}

    async def call_next(_ctx: object) -> dict[str, object]:
        return expected

    result = await SanitizeErrorsMiddleware()(_context("tools/call"), call_next)

    assert result is expected


async def test_unexpected_exceptions_become_generic_mcp_errors() -> None:
    async def call_next(_ctx: object) -> None:
        raise RuntimeError("database password=hunter2")

    with pytest.raises(MCPError) as exc_info:
        await SanitizeErrorsMiddleware()(_context("tools/call"), call_next)

    assert exc_info.value.code == -32603
    assert exc_info.value.message == INTERNAL_ERROR_MESSAGE
    assert "hunter2" not in exc_info.value.message


async def test_mcp_errors_pass_through() -> None:
    original = MCPError(code=-32602, message="Invalid params")

    async def call_next(_ctx: object) -> None:
        raise original

    with pytest.raises(MCPError) as exc_info:
        await SanitizeErrorsMiddleware()(_context("tools/call"), call_next)

    assert exc_info.value is original
