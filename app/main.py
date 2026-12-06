"""Uvicorn entry point for local development, Docker, and Render."""

from __future__ import annotations

import uvicorn

from app.config import get_settings
from app.core.logging import configure_logging
from app.server import create_app

settings = get_settings()
configure_logging(settings.log_level)

app = create_app(settings)


def main() -> None:
    """Run the server on HOST:PORT from the environment."""
    uvicorn.run(
        app,
        host=settings.host,
        port=settings.port,
        log_config=None,  # keep the structured JSON logging configured above
        access_log=False,  # request logging is handled by middleware
        proxy_headers=True,
        forwarded_allow_ips="*",
    )


if __name__ == "__main__":
    main()
