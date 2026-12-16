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

# Expose SSE / HTTP proxy port
EXPOSE 8080

ENTRYPOINT ["mcp-proxy"]
CMD ["--transport", "sse", "--port", "8080", "--host", "0.0.0.0", "--allowed-host", "mcp-hub:*", "--allowed-host", "ai-mcp-hub:*", "--allowed-host", "host.docker.internal:*", "--pass-environment", "--named-server-config", "/app/mcp_servers.json"]
