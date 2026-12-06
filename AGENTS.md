# AGENTS.md

Guidance for coding agents working on this repository.

## What this project is

A remote MCP server over Streamable HTTP, deployed on Render. It uses the
official MCP Python SDK (`mcp==2.3.0`) and Uvicorn. The SDK v2 renamed
`FastMCP` to `MCPServer` (`mcp.server.mcpserver`); use the v2 APIs, not v1
examples. Domain integrations (Kafka etc.) are intentionally out of scope for
now.

## Commands

```bash
# setup
uv venv --python 3.12
uv pip install -r requirements-dev.txt

# run locally
python -m app.main            # HOST/PORT env vars, default 0.0.0.0:8000

# quality gates (must pass before committing)
ruff check .
ruff format --check .
pytest
```

Use `ruff format .` to apply formatting. A single module-scoped Uvicorn server
backs the end-to-end MCP tests; keep tests hermetic (`Settings(_env_file=None)`).

## Layout and conventions

- `app/config.py`: all runtime settings via `pydantic-settings`. Add new env
  vars here, document them in `.env.example` and `README.md`, and validate them
  at startup. Production must keep requiring `MCP_API_TOKEN`.
- `app/server.py`: `create_app()` is the only place that wires the MCPServer,
  routes, and middleware. Do not duplicate app construction in `main.py`.
- `app/tools/`: one module per tool group, each exposing
  `register_tools(mcp, settings, started_at)`. Tools use typed Pydantic return
  models so structured output and output schemas stay in sync.
- `app/auth/middleware.py`: pure ASGI middleware; `/health` must stay public.
  Never log or echo tokens. Use constant-time comparison.
- `app/core/logging.py`: JSON logs. Only add fields to `_SAFE_EXTRA_FIELDS`;
  never log headers, bodies, or query strings.
- `app/core/middleware.py`: sanitizes tool/JSON-RPC errors. Keep raw exception
  text in logs only.

## Adding an MCP tool

1. Add a `BaseModel` result type with `Field(description=...)`.
2. Register it with `@mcp.tool(name=..., description=..., annotations=...)` in
   a `register_tools` function.
3. Mark read-only tools with `ToolAnnotations(read_only_hint=True)`.
4. Add an end-to-end test in `tests/test_mcp.py` using `mcp_session()`.
5. Run all quality gates.

## Deployment notes

- `render.yaml` defines the free Python web service, health check, and a
  generated `MCP_API_TOKEN`. Do not commit real secrets.
- `Dockerfile` runs as a non-root user and uses `python -m app.main`, which obeys
  Render's dynamic `PORT`.
- Keep the service stateless; do not add in-memory state that breaks across
  Render restarts or multiple clients.
- MCP endpoint is `/mcp`; the unauthenticated health endpoint is `/health`.
