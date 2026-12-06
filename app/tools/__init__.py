"""MCP tools exposed by this server."""

from app.tools.health import register_tools

__all__ = ["register_tools"]
