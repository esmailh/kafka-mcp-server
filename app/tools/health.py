"""Utility MCP tools and the HTTP health endpoint."""

from __future__ import annotations

import platform
import time
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.config import Settings


def _now() -> datetime:
    return datetime.now(UTC)


def _sdk_version() -> str:
    try:
        return version("mcp")
    except PackageNotFoundError:  # pragma: no cover - the SDK is a hard dependency
        return "unknown"


class PingResult(BaseModel):
    """Result returned by the ``ping`` tool."""

    success: bool = Field(description="Always true when the server handled the call.")
    message: str | None = Field(description="The message sent by the client, if any.")
    server_time: datetime = Field(description="Server time in UTC (ISO 8601).")


class ServerInfoResult(BaseModel):
    """Static and runtime information about this MCP server."""

    name: str = Field(description="Configured server name.")
    version: str = Field(description="Application version.")
    python_version: str = Field(description="Python interpreter version.")
    mcp_sdk_version: str = Field(description="Installed MCP Python SDK version.")
    environment: str = Field(description="Deployment environment name.")
    timestamp: datetime = Field(description="Current server time in UTC (ISO 8601).")


class HealthCheckResult(BaseModel):
    """Health snapshot of the running MCP server."""

    healthy: bool = Field(description="Whether the server process is healthy.")
    status: str = Field(description="Human-readable status, e.g. 'ok'.")
    version: str = Field(description="Application version.")
    uptime_seconds: float = Field(description="Seconds since the process started.")


def register_tools(mcp: MCPServer, settings: Settings, started_at: float) -> None:
    """Register the initial MCP tools on ``mcp``."""

    @mcp.tool(
        name="ping",
        description=(
            "Check that the MCP server is reachable and responsive. "
            "Echoes an optional message and returns the server time in UTC."
        ),
        annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False),
    )
    def ping(message: str | None = None) -> PingResult:
        """Echo an optional message together with the server timestamp."""
        return PingResult(success=True, message=message, server_time=_now())

    @mcp.tool(
        name="server_info",
        description=(
            "Return information about this MCP server: name, application version, "
            "Python version, MCP SDK version, environment, and current UTC time."
        ),
        annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False),
    )
    def server_info() -> ServerInfoResult:
        """Return server, runtime and SDK information."""
        return ServerInfoResult(
            name=settings.server_name,
            version=settings.app_version,
            python_version=platform.python_version(),
            mcp_sdk_version=_sdk_version(),
            environment=settings.environment,
            timestamp=_now(),
        )

    @mcp.tool(
        name="health_check",
        description=(
            "Report the overall health of the MCP server, including its status, "
            "application version, and uptime in seconds."
        ),
        annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False),
    )
    def health_check() -> HealthCheckResult:
        """Return the current health snapshot of the server."""
        return HealthCheckResult(
            healthy=True,
            status="ok",
            version=settings.app_version,
            uptime_seconds=round(time.monotonic() - started_at, 3),
        )

    @mcp.custom_route("/health", methods=["GET"], include_in_schema=False)
    async def http_health(_request: Request) -> Response:
        """Unauthenticated liveness endpoint used by Render health checks."""
        return JSONResponse(
            {
                "status": "ok",
                "service": settings.server_name,
                "version": settings.app_version,
                "uptime_seconds": round(time.monotonic() - started_at, 3),
                "timestamp": _now().isoformat(),
            },
            headers={"Cache-Control": "no-store"},
        )
