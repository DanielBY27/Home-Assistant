# Central AI & MCP Docker Stack

Centralized Docker Compose infrastructure for **Claude Code**, **Antigravity (AGY)**, and local web interfaces on Windows (PowerShell / Docker Desktop).

It combines a **Free-Tier-First LiteLLM Proxy**, a unified **MCP SSE Hub** (`mcp-proxy`), a local **SearXNG** meta-search engine, **Open WebUI** for prompt preparation, and **AgentsView** backed by **PostgreSQL** for persistent session and spend observability.

---

## 1. Architecture & Services Overview

| Service | Container Name | Host Port | Description |
| :--- | :--- | :--- | :--- |
| **PostgreSQL** | `ai-postgres` | *(internal `5432`)* | PostgreSQL 16 (`alpine`) hosting `litellm` and `agentsview` databases |
| **LiteLLM Proxy** | `ai-litellm` | `4000` | LLM Proxy with Free-to-Paid routing, fallbacks & Admin UI (`/ui`) |
| **MCP-Hub** | `ai-mcp-hub` | `8080` | `mcp-proxy` exposing `memory`, `google_workspace`, `home_assistant` & `web_search` via SSE |
| **SearXNG** | `ai-searxng` | `8081` | Local privacy-respecting meta-search engine with JSON API enabled |
| **Open WebUI** | `ai-open-webui` | `3000` | Local web chat pre-configured with LiteLLM (`cheap-tasks`) |
| **AgentsView** | `ai-agentsview` | `3001` | Session analytics dashboard (`pg-serve` mode with `--push-watch`) |

### Directory Structure

```text
.docker/
├── docker-compose.yml       # 6-service stack definition
├── docker-up.ps1            # Startup, build & HTTP health-check script
├── docker-down.ps1          # Graceful shutdown script
├── .env.example             # Environment variable template (copy to .env)
├── .gitignore               # Protects secrets, credentials, data & logs
├── README.md                # Stack & client configuration guide
├── postgres-init/
│   └── 01-init-dbs.sql      # Creates secondary 'agentsview' database on init
├── litellm/
│   └── litellm_config.yaml  # Model aliases, Free->Paid router & DB logging
├── mcp-hub/
│   ├── Dockerfile           # mcp-proxy + nodejs/npm + python3/uv + google_workspace
│   └── mcp_servers.json     # MCP server definitions exposed at /servers/<name>/sse
├── searxng/
│   └── settings.yml         # JSON output enabled, internal limiter disabled
├── credentials/             # Service Account / OAuth JSONs (gitignored, see credentials/README.md)
├── data/                    # Persistent volumes (memory, open-webui, postgres)
└── logs/                    # Service logs (litellm, mcp-hub)
```

---

## 2. Quick Start (Lifecycle Scripts)

1. **Configure Environment Variables:**
   Copy [`.env.example`](./.env.example) to `.env` and fill in your API keys, passwords, and tokens:
   ```powershell
   Copy-Item .\.docker\.env.example .\.docker\.env
   ```
   *(Ensure `.docker/credentials/service_account.json` is in place for Google Workspace — see [`credentials/README.md`](./credentials/README.md)).*

2. **Start the Stack:**
   ```powershell
   .\.docker\docker-up.ps1
   ```
   This script verifies the Docker daemon, checks `.env`, runs `docker compose up -d --build`, waits for all HTTP health checks (`4000`, `8080`, `8081`, `3000`, `3001`), and prints the service dashboard.

3. **Stop the Stack:**
   ```powershell
   .\.docker\docker-down.ps1
   ```

---

## 3. Client Configuration

### 3.1 Claude Code (`~/.claude.json`)

Add the following `mcpServers` block to your `~/.claude.json` configuration to connect Claude Code directly to the central MCP SSE Hub without spawning duplicate local containers:

```json
{
  "mcpServers": {
    "memory": { "type": "sse", "url": "http://localhost:8080/servers/memory/sse" },
    "google_workspace": { "type": "sse", "url": "http://localhost:8080/servers/google_workspace/sse" },
    "home_assistant": { "type": "sse", "url": "http://localhost:8080/servers/home_assistant/sse" },
    "web_search": { "type": "sse", "url": "http://localhost:8080/servers/web_search/sse" }
  }
}
```

#### Connecting Claude Code to LiteLLM Proxy

To route Claude Code LLM requests through LiteLLM (enabling Free-to-Paid fallback and spend tracking in PostgreSQL), set the following environment variables in your PowerShell profile or session before launching `claude`:

```powershell
$env:ANTHROPIC_BASE_URL = "http://localhost:4000"
$env:ANTHROPIC_AUTH_TOKEN = "<LITELLM_MASTER_KEY>"
```

**Verifying Tool-Calling Compatibility:**
LiteLLM automatically translates Anthropic Messages API requests (including `tools` and `tool_choice` blocks) to the configured upstream models (`fast-agent` / `smart-agent`). You can verify tool-calling compatibility with a quick test request:

```powershell
$headers = @{
  "x-api-key"         = "<LITELLM_MASTER_KEY>"
  "anthropic-version" = "2023-06-01"
  "Content-Type"      = "application/json"
}
$body = @{
  model      = "fast-agent"
  max_tokens = 256
  tools      = @(
    @{
      name         = "get_entity_state"
      description  = "Retrieve the current state of a Home Assistant entity."
      input_schema = @{
        type       = "object"
        properties = @{ entity_id = @{ type = "string" } }
        required   = @("entity_id")
      }
    }
  )
  messages   = @(
    @{ role = "user"; content = "Check the state of sensor.scb_dc1_power using the tool." }
  )
} | ConvertTo-Json -Depth 6

Invoke-RestMethod -Uri "http://localhost:4000/v1/messages" -Method Post -Headers $headers -Body $body
```
Confirm that the response contains a `stop_reason: "tool_use"` block with `name: "get_entity_state"`.

---

### 3.2 Antigravity (`~/.gemini/config/mcp_config.json`)

Configure Antigravity (AGY) to use the central MCP SSE endpoints by adding the following to `~/.gemini/config/mcp_config.json`:

```json
{
  "mcpServers": {
    "memory": { "serverUrl": "http://localhost:8080/servers/memory/sse" },
    "google_workspace": { "serverUrl": "http://localhost:8080/servers/google_workspace/sse" },
    "home_assistant": { "serverUrl": "http://localhost:8080/servers/home_assistant/sse" },
    "web_search": { "serverUrl": "http://localhost:8080/servers/web_search/sse" }
  }
}
```

---

### 3.3 Web Interfaces & Observability (Open WebUI, LiteLLM & AgentsView)

#### Open WebUI (`http://localhost:3000`)
* **URL:** `http://localhost:3000`
* **Pre-configured Backend:** Connected internally to `http://litellm:4000/v1` using `LITELLM_MASTER_KEY`.
* **Pre-configured MCP Tool Servers:** Automatically connected via `TOOL_SERVER_CONNECTIONS` to all four StreamableHTTP endpoints on `http://mcp-hub:8080/servers/<name>/mcp` (`memory`, `google_workspace`, `home_assistant`, `web_search`).
* **Default Model:** `cheap-tasks` (strictly routed to the free-tier `gemini/gemini-3.8-flash` key).
* **Use Case:** Ideal for drafting prompts, pre-analyzing logs, or preparing task specifications in the browser without consuming paid agent tokens.

#### LiteLLM Cost & Usage Dashboard (`http://localhost:4000/ui`)
* **URL:** `http://localhost:4000/ui`
* **Authentication:** Sign in with username `admin` and your `LITELLM_MASTER_KEY` from `.env`.
* **Features:** Real-time and historical token consumption, cost tracking per model alias (`fast-agent`, `fast-agent-paid`, `smart-agent`, `smart-agent-paid`, `smart-agent-claude`, `cheap-tasks`), built-in MCP Gateway (`mcp_servers` connected to `http://mcp-hub:8080/servers/<name>/mcp`), and fallback inspection backed by the `litellm` PostgreSQL database.

#### AgentsView Session Dashboard (`http://localhost:3001`)
* **URL:** `http://localhost:3001`
* **Container Mode (`pg-serve` + `--push-watch`):** The `ai-agentsview` container automatically mounts your host agent folders (`~/.claude`, `~/.gemini`, `~/.cline`, `~/.copilot`) read-only and continuously syncs session transcripts into the internal `agentsview` PostgreSQL database.
* **Manual Host Sync (`agentsview pg push`):**
  If you also run the `agentsview` CLI directly on the Windows host (or want to manually trigger a push from host-side transcripts when PostgreSQL port `5432` is exposed to `127.0.0.1:5432`), run:
  ```powershell
  # Option A: Trigger a one-shot sync directly inside the running container (no host port 5432 needed)
  docker exec ai-agentsview agentsview pg push

  # Option B: Run from Windows host CLI (requires exposing port "127.0.0.1:5432:5432" on ai-postgres)
  $env:AGENTSVIEW_PG_URL = "postgres://ai_admin:<POSTGRES_PASSWORD>@localhost:5432/agentsview?sslmode=disable"
  $env:AGENTSVIEW_PG_ALLOW_INSECURE = "true"
  agentsview pg push
  ```

---

## 4. Available LiteLLM Model Aliases

Configured in [`litellm/litellm_config.yaml`](./litellm/litellm_config.yaml):

| Alias | Primary Upstream | Fallback Chain (on HTTP 429 / Quota Error) | Intended Use |
| :--- | :--- | :--- | :--- |
| `fast-agent` | `gemini/gemini-3.8-flash` (Free Key) | `fast-agent-paid` (`gemini-3.8-flash` Paid Key) | Routine coding, fast agent loops |
| `smart-agent` | `gemini/gemini-4-neon` (Free Key) | `smart-agent-paid` -> `smart-agent-claude` (`claude-sonnet-5-5`) | Architecture, complex debugging |
| `cheap-tasks` | `gemini/gemini-3.8-flash` (Free Key) | *(None — strictly free-tier)* | Open WebUI chat & background tasks |
