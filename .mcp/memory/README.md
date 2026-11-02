# Memory Knowledge Graph MCP Server

Model Context Protocol (MCP) Server for persistent knowledge graph memory (`@modelcontextprotocol/server-memory` / `mcp/memory`), used to maintain and query entities, relations, and observations across Home Assistant & EMHASS development sessions.

## Directory Structure

```
.mcp/memory/
├── Dockerfile          # Container definition for memory MCP server
├── README.md           # Documentation and usage guide
└── data/
    └── memory.json     # Persistent knowledge graph file (JSON lines format)
```

## Available MCP Tools

| Tool | Description |
| :--- | :--- |
| `create_entities(entities)` | Create multiple new entities in the knowledge graph |
| `create_relations(relations)` | Create multiple new relations between entities in the knowledge graph |
| `add_observations(observations)` | Add new observations to existing entities in the knowledge graph |
| `delete_entities(entityNames)` | Delete multiple entities and their associated relations |
| `delete_observations(deletions)` | Delete specific observations from entities |
| `delete_relations(relations)` | Delete multiple relations from the knowledge graph |
| `read_graph()` | Read the entire knowledge graph |
| `search_nodes(query)` | Search for nodes in the knowledge graph based on a query |
| `open_nodes(names)` | Open specific nodes in the knowledge graph by their names |

## Running the MCP Server

### Via Antigravity MCP Config (`mcp_config.json`)
Configure in `~/.gemini/config/mcp_config.json`:

```json
{
  "mcpServers": {
    "memory": {
      "command": "docker",
      "args": [
        "run",
        "-i",
        "--rm",
        "-v",
        "c:/Users/Daniel/Documents/git/Home-Assistant/.mcp/memory/data:/app/data",
        "-e",
        "MEMORY_FILE_PATH=/app/data/memory.json",
        "mcp/memory:latest"
      ]
    }
  }
}
```

### Standalone Docker Build & Run
```bash
docker build -t home-assistant-memory .mcp/memory
docker run -i --rm -v "${PWD}/.mcp/memory/data:/app/data" -e MEMORY_FILE_PATH=/app/data/memory.json home-assistant-memory
```
