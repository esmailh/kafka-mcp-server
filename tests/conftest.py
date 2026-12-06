"""Shared pytest fixtures and helpers."""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager

import uvicorn
from httpx2 import AsyncClient
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from starlette.applications import Starlette

from app.config import Settings

TEST_TOKEN = "test-token-0123456789abcdef"


def build_settings(**overrides: object) -> Settings:
    """Build settings without reading a developer's local ``.env`` file."""
    values: dict[str, object] = {"environment": "development"}
    values.update(overrides)
    return Settings(_env_file=None, **values)  # type: ignore[arg-type,call-arg]


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@contextmanager
def run_server(app: Starlette) -> Iterator[str]:
    """Run ``app`` with uvicorn in a background thread and yield its base URL."""
    port = _free_port()
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            log_level="warning",
            access_log=False,
            lifespan="on",
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not server.started:
        if time.monotonic() > deadline:
            raise RuntimeError("uvicorn server did not start in time")
        time.sleep(0.02)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=15)
        if thread.is_alive():  # pragma: no cover - defensive
            raise RuntimeError("uvicorn server did not stop in time")


@asynccontextmanager
async def mcp_session(base_url: str, token: str | None = None) -> AsyncIterator[ClientSession]:
    """Open an initialized MCP session against a running server."""
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    # Nested transports make each lifetime explicit.
    async with AsyncClient(headers=headers, timeout=20) as http_client:  # noqa: SIM117
        async with streamable_http_client(f"{base_url}/mcp", http_client=http_client) as (
            read_stream,
            write_stream,
        ):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                yield session
