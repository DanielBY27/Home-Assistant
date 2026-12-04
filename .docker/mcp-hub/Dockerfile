FROM ghcr.io/sparfenyuk/mcp-proxy:latest

USER root

# Install nodejs, npm, curl, and ca-certificates via Alpine apk
RUN apk add --no-cache \
    nodejs \
    npm \
    curl \
    ca-certificates

# Install uv & uvx for running uvx-based MCP servers (e.g. ha-mcp)
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

# Pre-install memory server and searxng MCP server globally
RUN npm install -g @modelcontextprotocol/server-memory mcp-searxng

# Set work directory
WORKDIR /app

# Copy Google Workspace MCP package requirements and source
COPY google_workspace_requirements.txt /app/google_workspace_requirements.txt
RUN uv pip install --no-cache -r /app/google_workspace_requirements.txt --python /app/.venv/bin/python3

COPY google_workspace /app/google_workspace

ENV PYTHONPATH=/app/google_workspace/src

# Expose SSE / HTTP proxy port
EXPOSE 8080

ENTRYPOINT ["mcp-proxy"]
CMD ["--transport", "sse", "--port", "8080", "--host", "0.0.0.0", "--allowed-host", "mcp-hub:*", "--allowed-host", "ai-mcp-hub:*", "--allowed-host", "host.docker.internal:*", "--pass-environment", "--named-server-config", "/app/mcp_servers.json"]
