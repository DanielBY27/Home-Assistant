# Google Workspace MCP Server

Model Context Protocol (MCP) Server for Google Drive and Google Sheets integration, used for automated Solcast forecast logging and analysis in the Home Assistant & EMHASS environment.

## Directory Structure

```
.mcp/google_workspace/
├── Dockerfile          # Dedicated standalone container definition
├── requirements.txt    # Python package dependencies
├── pyproject.toml      # Standard PEP 517/621 package metadata
├── README.md           # Documentation and usage guide
└── src/
    └── google_workspace/
        ├── __init__.py
        ├── auth.py         # Google OAuth2 & Service Account authentication
        ├── cli.py          # Command line interface
        ├── drive_sheets.py # Google Drive & Sheets API client operations
        ├── mcp_server.py   # MCP Server implementation (stdio transport)
        └── solcast_sync.py # Solcast data parsing, sync, and pivot calculation
```

## Available MCP Tools

| Tool | Description |
| :--- | :--- |
| `read_sheet(spreadsheet_id, range_name)` | Reads cell values from a Google Spreadsheet |
| `append_sheet(spreadsheet_id, range_name, values)` | Appends rows to a spreadsheet |
| `update_sheet(spreadsheet_id, range_name, values)` | Overwrites specific cell ranges |
| `clear_sheet(spreadsheet_id, range_name)` | Clears values in a range |
| `list_drive_files(query, page_size)` | Lists or searches files in Google Drive |
| `get_drive_file(file_id)` | Gets metadata of a specific file |
| `create_drive_file(name, mime_type, folder_id, content)` | Creates a new file or spreadsheet |
| `update_drive_file(file_id, content, mime_type)` | Updates text/data content of a file |
| `delete_drive_file(file_id, permanent)` | Moves a file to trash or permanently deletes it |

## Running the MCP Server

### Via Global / Antigravity MCP Config
Configure in `~/.gemini/config/mcp_config.json`:

```json
{
  "mcpServers": {
    "google_workspace": {
      "command": "docker",
      "args": [
        "run",
        "-i",
        "--rm",
        "-v",
        "${workspaceFolder}:/app",
        "-e",
        "PYTHONPATH=/app/.mcp/google_workspace/src:/app",
        "-w",
        "/app",
        "home-assistant-tests",
        "python",
        "-m",
        "google_workspace.mcp_server"
      ]
    }
  }
}
```

### Docker
This server runs inside the central `ai-mcp-hub` container (see `.docker/README.md`) and is exposed at `http://localhost:8080/servers/google_workspace/sse`. No standalone container is needed.
