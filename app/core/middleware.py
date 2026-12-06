"""Server middleware that keeps internal error details away from clients."""

from __future__ import annotations

import logging
from typing import Any

from mcp.server.context import HandlerResult, ServerRequestContext
from mcp.shared.exceptions import MCPError
from mcp.types import CallToolResult

logger = logging.getLogger("app.mcp")

INTERNAL_ERROR_MESSAGE = "The server could not complete the request."
TOOL_ERROR_MESSAGE = "Tool execution failed. Please check the input and try again."


class SanitizeErrorsMiddleware:
    """Replace internal exception details with stable, safe messages.

    The MCP SDK otherwise puts raw exception text (including validation
    internals) into tool results and JSON-RPC error messages. Full details are
    logged server-side instead.
    """

    async def __call__(
        self,
        ctx: ServerRequestContext[Any, Any],
        call_next: Any,
    ) -> HandlerResult:
        try:
            result = await call_next(ctx)
        except MCPError:
            raise
        except Exception:
            logger.exception(
                "Unhandled error while handling MCP request",
                extra={"event": "mcp_error", "http_method": ctx.method},
            )
            raise MCPError(code=-32603, message=INTERNAL_ERROR_MESSAGE) from None

        if ctx.method == "tools/call" and _is_error_result(result):
            tool_name = _tool_name(ctx.params)
            logger.warning(
                "Tool call failed",
                extra={"event": "tool_error", "tool_name": tool_name},
            )
            return {
                "content": [{"type": "text", "text": TOOL_ERROR_MESSAGE}],
                "isError": True,
            }
        return result


def _is_error_result(result: HandlerResult) -> bool:
    if isinstance(result, CallToolResult):
        return result.is_error
    if isinstance(result, dict):
        return bool(result.get("isError") or result.get("is_error"))
    return False


def _tool_name(params: Any) -> str:
    if isinstance(params, dict):
        name = params.get("name")
        if isinstance(name, str):
            return name
    return "unknown"
