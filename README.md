# Kafka MCP Server

A production-oriented **Remote MCP Server** built with Python and the official
[MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk). It exposes
a **Streamable HTTP** endpoint at `/mcp`, so MCP clients only need a URL (and,
in production, a bearer token) to connect. There is no local installation or
process to run on client machines.

This repository is currently an **MCP infrastructure foundation**: it ships
connectivity/health tools and the deployment plumbing, but no Kafka, Schema
Registry, or database integration yet.

- Python 3.12+
- MCP Python SDK 2.3 (`MCPServer`, the successor of `FastMCP` in SDK v2)
- Streamable HTTP transport, stateless mode, JSON responses
- Optional Bearer token authentication
- Structured JSON logging
- Docker, Render Blueprint, and GitHub Actions CI

## Architecture

```text
MCP client (VS Code / OpenCode / Inspector / SDK)
        │
        │  HTTPS  POST /mcp   Authorization: Bearer <token>
        ▼
┌──────────────────────────────────────────────────────┐
│ Uvicorn / Starlette                                  │
│                                                      │
│  RequestLoggingMiddleware   JSON logs + X-Request-ID  │
│  BearerAuthMiddleware       401 unless token matches │
│                                                      │
│  /mcp   MCP Streamable HTTP (stateless, JSON)        │
│           ├── ping                                   │
│           ├── server_info                            │
│           └── health_check                           │
│  /health  unauthenticated liveness endpoint          │
└──────────────────────────────────────────────────────┘
```

Key implementation points:

- `app/main.py` builds the ASGI app and runs Uvicorn on `HOST`/`PORT`.
- `app/server.py` creates the `MCPServer`, enables stateless Streamable HTTP,
  registers tools, and installs middleware.
- `app/tools/health.py` contains the tools and the `/health` route.
- `app/auth/middleware.py` implements constant-time Bearer token checks.
- `app/core/middleware.py` sanitizes MCP error messages so internal exception
  text is logged server-side but never returned to clients.

## Prerequisites

- Python 3.12 or newer
- Optional: Docker
- Optional: a Render account for deployment

## Local development

With [uv](https://docs.astral.sh/uv/):

```bash
uv venv --python 3.12
uv pip install -r requirements-dev.txt
```

With standard Python:

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
```

Create a local configuration file and generate a token:

```bash
cp .env.example .env        # Windows: copy .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Put the generated value in `.env` as `MCP_API_TOKEN=...`, then start the server:

```bash
python -m app.main
```

The server listens on `http://0.0.0.0:8000`:

- MCP endpoint: `http://127.0.0.1:8000/mcp`
- Health endpoint: `http://127.0.0.1:8000/health`

Quick checks:

```bash
curl http://127.0.0.1:8000/health
curl -X POST http://127.0.0.1:8000/mcp \
  -H "Authorization: Bearer $MCP_API_TOKEN" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"curl","version":"1.0"}}}'
```

## Environment variables

| Variable        | Required | Default            | Description                                                        |
| --------------- | -------- | ------------------ | ------------------------------------------------------------------ |
| `HOST`          | No       | `0.0.0.0`          | Bind address.                                                      |
| `PORT`          | No       | `8000`             | Bind port. Render sets this automatically.                         |
| `ENVIRONMENT`   | No       | `development`      | `development`, `staging`, `production`, or `test`.                  |
| `LOG_LEVEL`     | No       | `INFO`             | `DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL`.                |
| `MCP_API_TOKEN` | Prod     | unset              | Bearer token for `/mcp`. Minimum 16 characters.                    |
| `APP_VERSION`   | No       | `0.1.0`            | Version reported by the MCP tools and `/health`.                   |
| `SERVER_NAME`   | No       | `kafka-mcp-server` | Name reported during MCP initialization and by `server_info`.      |

Validation happens at startup:

- `PORT` must be between 1 and 65535.
- `ENVIRONMENT` and `LOG_LEVEL` must be one of the documented values.
- A configured `MCP_API_TOKEN` must be at least 16 characters.
- When `ENVIRONMENT=production`, `MCP_API_TOKEN` is mandatory and the process
  refuses to start without it.

`python-dotenv` support is included through `pydantic-settings`, so a local
`.env` file is read automatically. Never commit `.env`.

## Authentication

Authentication is optional in development and required in production:

- Token set: every request except `GET /health` must send
  `Authorization: Bearer <token>`. Anything else receives `401` with a
  `WWW-Authenticate: Bearer` header.
- Token unset (development/staging/test only): `/mcp` is open. The server logs
  a prominent warning at startup. This is intended for local development only.
- Comparison uses `hmac.compare_digest` over SHA-256 digests, so it is
  constant-time even for different-length values.
- Tokens and authorization headers are never logged.

Generate a token with:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

## Tests and quality checks

```bash
pytest
ruff check .
ruff format --check .
```

The suite covers configuration validation, the health endpoint, authentication
enabled/disabled, unauthorized and malformed requests, tool registration and
execution, multiple concurrent MCP clients, and error sanitization. The MCP
tests speak the real protocol over Streamable HTTP using the official SDK
client against a live Uvicorn server.

## Docker

```bash
docker build -t kafka-mcp-server .
docker run --rm -p 8000:8000 \
  -e ENVIRONMENT=production \
  -e MCP_API_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')" \
  kafka-mcp-server
```

The image runs as a non-root user, installs only production dependencies, and
honors `HOST`/`PORT` at runtime.

## Deploy to Render

### Blueprint (recommended)

1. Push this repository to GitHub.
2. In the Render Dashboard choose **New → Blueprint** and select the repository.
3. Render reads `render.yaml` and creates the free Python web service with:
   - Build: `pip install -r requirements.txt`
   - Start: `python -m app.main`
   - Health check: `/health`
   - `ENVIRONMENT=production` and a generated `MCP_API_TOKEN`
4. After the first deploy, open **Dashboard → your service → Environment**,
   reveal `MCP_API_TOKEN`, and store it in your MCP client configuration.
5. Confirm the deployment in the logs and open
   `https://YOUR-SERVICE.onrender.com/health`.

### Manual setup

Create a **Web Service** with:

- Runtime: Python 3.12
- Build command: `pip install -r requirements.txt`
- Start command: `python -m app.main`
- Health check path: `/health`
- Environment variables: `ENVIRONMENT=production`, `LOG_LEVEL=INFO`, and
  `MCP_API_TOKEN` (generate a strong random value).

Do not hardcode the public URL anywhere; clients configure it themselves.

### Render free tier limitations

- The service **spins down after inactivity** and cold starts can take roughly
  30–60 seconds. The first MCP request after idle may time out in a client with
  an aggressive timeout; retry once and the service will be warm.
- Free instances have limited CPU/RAM and no persistent disk. That is fine for
  this stateless server.
- Render restarts free services periodically.
- The `MCP_API_TOKEN` generated by the Blueprint lives only in Render's
  environment settings. If you recreate the service, a new token is generated.

## MCP endpoint configuration

Remote endpoint:

```text
https://YOUR-SERVICE.onrender.com/mcp
```

Clients need only this URL plus the bearer token. The server uses stateless
Streamable HTTP with JSON responses, so initialization and tool calls are
independent requests and multiple clients can connect concurrently.

### VS Code

Create `.vscode/mcp.json` (or use the MCP: Add Server command):

```json
{
  "inputs": [
    {
      "type": "promptString",
      "id": "mcp-token",
      "description": "MCP API token",
      "password": true
    }
  ],
  "servers": {
    "kafka-mcp-server": {
      "type": "http",
      "url": "https://YOUR-SERVICE.onrender.com/mcp",
      "headers": {
        "Authorization": "Bearer ${input:mcp-token}"
      }
    }
  }
}
```

### OpenCode

Add this to `opencode.json` (project) or `~/.config/opencode/opencode.json`
(global):

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "kafka-mcp-server": {
      "type": "remote",
      "url": "https://YOUR-SERVICE.onrender.com/mcp",
      "headers": {
        "Authorization": "Bearer {env:MCP_API_TOKEN}"
      },
      "enabled": true
    }
  }
}
```

Set `MCP_API_TOKEN` in the environment where OpenCode runs.

### MCP Inspector

```bash
npx @modelcontextprotocol/inspector
```

Choose **Streamable HTTP**, enter
`https://YOUR-SERVICE.onrender.com/mcp`, and add the `Authorization` header.

## Troubleshooting

| Symptom | Likely cause / fix |
| --- | --- |
| `401 unauthorized` | Missing/incorrect token. Send `Authorization: Bearer <token>`; confirm the token in Render's environment settings. |
| `404` from the service | The endpoint must be `/mcp`; `/health` is the only other route. |
| Request hangs or `406` | Send `Accept: application/json, text/event-stream`. Official MCP clients do this automatically. |
| First request after idle is slow | Render free-tier cold start. Retry after the service wakes. |
| Server exits at startup with `MCP_API_TOKEN is required` | `ENVIRONMENT=production` requires a token. Set it or use `development`. |
| Tool call returns "Tool execution failed" | The detailed error is in the server logs; inspect Render logs by request ID. |
| Authentication unexpectedly disabled | `MCP_API_TOKEN` is empty. The startup warning confirms this. |
| Local tests fail on import | Install `requirements-dev.txt` and run from the repository root. |

Logs are single-line JSON. Use the `request_id` field to correlate a client
request with its log line; tokens and authorization headers never appear.

## Repository layout

```text
app/
├── main.py            # Uvicorn entry point
├── server.py          # MCP server + ASGI app factory
├── config.py          # pydantic-settings configuration
├── auth/middleware.py # bearer token middleware
├── core/logging.py    # JSON logging + request middleware
├── core/middleware.py # MCP error sanitization
└── tools/health.py    # ping, server_info, health_check, GET /health
tests/
├── test_config.py
├── test_auth.py
├── test_health.py
├── test_mcp.py
└── test_middleware.py
```
