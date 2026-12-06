"""Structured JSON logging and request logging middleware."""

from __future__ import annotations

import json
import logging
import logging.config
import time
import uuid
from datetime import UTC, datetime
from typing import Any

from starlette.types import ASGIApp, Message, Receive, Scope, Send

# Extra attributes that are safe to expose in logs. Anything else supplied via
# ``extra=`` is ignored, which keeps headers, bodies and tokens out of logs.
_SAFE_EXTRA_FIELDS = (
    "request_id",
    "http_method",
    "http_path",
    "http_status",
    "duration_ms",
    "client_ip",
    "event",
    "tool_name",
    "environment",
    "auth_enabled",
)
_HEALTH_PATH = "/health"


class JsonFormatter(logging.Formatter):
    """Render log records as single-line JSON objects."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for field in _SAFE_EXTRA_FIELDS:
            value = getattr(record, field, None)
            if value is not None:
                payload[field] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=True, default=str)


def configure_logging(level: str = "INFO") -> None:
    """Configure root, application and uvicorn logging with JSON output."""
    log_level = level.upper()
    logging.config.dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "formatters": {"json": {"()": "app.core.logging.JsonFormatter"}},
            "handlers": {
                "default": {
                    "class": "logging.StreamHandler",
                    "formatter": "json",
                    "stream": "ext://sys.stdout",
                }
            },
            "root": {"handlers": ["default"], "level": log_level},
            "loggers": {
                "uvicorn": {"handlers": ["default"], "level": log_level, "propagate": False},
                "uvicorn.error": {
                    "handlers": ["default"],
                    "level": log_level,
                    "propagate": False,
                },
                # Access logs are emitted by RequestLoggingMiddleware instead so
                # that every line is structured and path-only (no query string).
                "uvicorn.access": {"handlers": [], "level": "WARNING", "propagate": False},
                "app": {"handlers": ["default"], "level": log_level, "propagate": False},
            },
        }
    )


class RequestLoggingMiddleware:
    """Log one structured line per HTTP request and add ``X-Request-ID``.

    The middleware never reads or logs request/response bodies or headers, so
    bearer tokens and payloads stay out of the logs.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.logger = logging.getLogger("app.request")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = uuid.uuid4().hex[:16]
        started_at = time.perf_counter()
        status_code = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                headers = list(message.get("headers", []))
                headers.append((b"x-request-id", request_id.encode("ascii")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            self.logger.exception(
                "Unhandled error while processing request",
                extra=self._extra(scope, request_id, 500, started_at),
            )
            raise
        finally:
            path = scope.get("path", "")
            level = logging.DEBUG if path == _HEALTH_PATH else logging.INFO
            self.logger.log(
                level,
                "HTTP request completed",
                extra=self._extra(scope, request_id, status_code, started_at),
            )

    @staticmethod
    def _extra(
        scope: Scope, request_id: str, status_code: int, started_at: float
    ) -> dict[str, Any]:
        client = scope.get("client")
        return {
            "event": "http_request",
            "request_id": request_id,
            "http_method": scope.get("method", ""),
            "http_path": scope.get("path", ""),
            "http_status": status_code,
            "duration_ms": round((time.perf_counter() - started_at) * 1000, 2),
            "client_ip": client[0] if client else None,
        }
