# Persistent Knowledge Graph Data (Memory MCP)

This directory stores the persistent knowledge base for the `@modelcontextprotocol/server-memory` MCP server within the central AI stack.

---

## Canonical Data Source

* **File:** `.docker/data/memory/memory.json`
* **Status:** This is the **new canonical source** for the Home Assistant project Knowledge Graph when using the central AI Docker stack.
* **Migration:** Migrated once from `.mcp/memory/data/memory.json`.
* **Important Notice:** Avoid parallel writes (host process and container writing simultaneously to different files) to prevent lock contention and graph divergence.
* **Version Control:** As tracked previously in `.mcp/memory/data/memory.json`, this canonical `memory.json` file is explicitly tracked in Git.

---

## MCP Hub Mount Configuration

In the central MCP hub (`ai-mcp-hub`) or memory container, this directory is mounted as a persistent volume:

```yaml
volumes:
  - ./data/memory:/data/memory
```

Server environment variable (`MEMORY_FILE_PATH`):
```bash
MEMORY_FILE_PATH=/data/memory/memory.json
```
