"""Optional Bearer token authentication for the MCP endpoint."""

from __future__ import annotations

import hashlib
import hmac
import logging

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

PUBLIC_PATHS = frozenset({"/health"})


def _digest(value: str) -> bytes:
    """Return a fixed-length digest so comparison time does not leak length."""
    return hashlib.sha256(value.encode("utf-8")).digest()


def token_matches(presented: str | None, expected: str) -> bool:
    """Compare tokens in constant time, including for different lengths."""
    if not presented:
        return False
    return hmac.compare_digest(_digest(presented), _digest(expected))


class BearerAuthMiddleware:
    """Reject requests without a valid ``Authorization: Bearer`` token.

    ``/health`` is always public so Render health checks keep working. The
    middleware does not log the Authorization header or the token.
    """

    def __init__(self, app: ASGIApp, token: str) -> None:
        self.app = app
        self._expected = token
        self.logger = logging.getLogger("app.auth")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("path") in PUBLIC_PATHS:
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        authorized = token_matches(_bearer_value(headers.get("authorization")), self._expected)
        if not authorized:
            self.logger.warning(
                "Rejected unauthorized MCP request",
                extra={
                    "event": "auth_rejected",
                    "http_method": scope.get("method", ""),
                    "http_path": scope.get("path", ""),
                    "http_status": 401,
                },
            )
            await self._send_unauthorized(scope, receive, send)
            return

        await self.app(scope, receive, send)

    @staticmethod
    async def _send_unauthorized(scope: Scope, receive: Receive, send: Send) -> None:
        response = JSONResponse(
            {"error": "unauthorized", "message": "Missing or invalid bearer token"},
            status_code=401,
            headers={"WWW-Authenticate": 'Bearer realm="mcp"'},
        )
        await response(scope, receive, send)


def _bearer_value(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, value = authorization.partition(" ")
    if scheme.lower() != "bearer" or not value.strip():
        return None
    return value.strip()
