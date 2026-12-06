"""MCP server and ASGI application factory."""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from mcp.server.mcpserver import MCPServer
from starlette.applications import Starlette

from app.auth.middleware import BearerAuthMiddleware
from app.config import Settings
from app.core.logging import RequestLoggingMiddleware
from app.core.middleware import SanitizeErrorsMiddleware
from app.tools import register_tools

MCP_PATH = "/mcp"

logger = logging.getLogger("app.server")


def create_mcp_server(settings: Settings, started_at: float) -> MCPServer:
    """Build the MCP server and register all tools."""
    mcp = MCPServer(
        name=settings.server_name,
        title="Kafka MCP Server",
        version=settings.app_version,
        instructions=(
            "Remote MCP infrastructure server. Use ping for connectivity checks, "
            "server_info for runtime details, and health_check for health status."
        ),
        middleware=[SanitizeErrorsMiddleware()],
    )
    register_tools(mcp, settings, started_at)
    return mcp


def _instrument_lifespan(app: Starlette, settings: Settings) -> None:
    """Add startup/shutdown logs around the MCP session manager lifespan."""
    original_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(application: Starlette) -> AsyncIterator[None]:
        logger.info(
            "Starting MCP server",
            extra={
                "event": "startup",
                "environment": settings.environment,
                "version": settings.app_version,
                "auth_enabled": settings.auth_enabled,
            },
        )
        async with original_lifespan(application):
            logger.info(
                "MCP server is ready",
                extra={"event": "ready", "http_path": MCP_PATH},
            )
            try:
                yield
            finally:
                logger.info("Stopping MCP server", extra={"event": "shutdown"})

    app.router.lifespan_context = lifespan


def create_app(settings: Settings | None = None) -> Starlette:
    """Create the ASGI application for the remote MCP server."""
    settings = settings or Settings()
    started_at = time.monotonic()
    mcp = create_mcp_server(settings, started_at)

    app = mcp.streamable_http_app(
        streamable_http_path=MCP_PATH,
        # Stateless + JSON responses keep every request independent, which works
        # well behind Render's proxy and for many concurrent remote clients.
        stateless_http=True,
        json_response=True,
        host=settings.host,
    )

    # Middleware added last runs first: logging wraps auth so rejected requests
    # are logged too. Both are path-based and never inspect headers or bodies.
    token = settings.bearer_token()
    if token is not None:
        app.add_middleware(BearerAuthMiddleware, token=token)
        logger.info("Bearer token authentication is enabled", extra={"event": "auth_enabled"})
    else:
        logger.warning(
            "Bearer token authentication is DISABLED because MCP_API_TOKEN is not set; "
            "use this only for local development",
            extra={"event": "auth_disabled"},
        )
    app.add_middleware(RequestLoggingMiddleware)

    _instrument_lifespan(app, settings)

    return app
