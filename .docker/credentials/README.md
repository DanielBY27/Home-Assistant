# Credentials for AI & MCP Docker Stack

This directory contains sensitive access credentials and OAuth / Service Account JSON files for MCP servers operating within the Docker stack.

> [!CAUTION]
> **Security Notice:** This directory and all key files contained within (except `.gitkeep` and this `README.md`) are strictly ignored by Git via `.docker/.gitignore`. Never commit real secrets, private keys, or tokens.

---

## 1. Google Workspace MCP Server

The Google Workspace MCP service (`drive_sheets.py`, `solcast_sync.py`, etc.) requires a Google Cloud Service Account.

### Provided File
* **File path:** `.docker/credentials/service_account.json`
* **Purpose:** Authentication against Google Drive API and Google Sheets API (e.g. for Solcast forecasts, logger sync, and evaluations).
* **Source location:** Migrated once from project folder `credentials/service_account.json`.
* **Required scopes:**
  * `https://www.googleapis.com/auth/drive`
  * `https://www.googleapis.com/auth/spreadsheets`

### Alternative OAuth2 Tokens (if required)
If interactive user login is used instead of a Service Account, the following files can be placed here:
* `client_secret.json`: Google OAuth client credentials.
* `token.json`: Generated user token (created during interactive OAuth authentication).

---

## 2. Docker Compose Integration (`docker-compose.yml`)

In the central MCP hub container (`ai-mcp-hub`), this directory is mounted as a volume:

```yaml
volumes:
  - ./credentials:/app/credentials:ro
```

Environment variable for Google Authentication inside container:
```bash
GOOGLE_APPLICATION_CREDENTIALS=/app/credentials/service_account.json
```
