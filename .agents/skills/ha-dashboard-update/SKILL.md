---
name: ha-dashboard-update
description: Safe inspection, validation, conversion, and live update workflow for Lovelace dashboards via container-first tooling (tools/run_dashboard_cli.ps1) and ha_mcp.
---

# HA Dashboard Update Skill

## Purpose
This skill provides the standardized workflow for safely inspecting, validating, converting, and updating Home Assistant Lovelace Dashboards using `ha_mcp` and the container-first tool `tools/run_dashboard_cli.ps1`.

---

## 1. Environment & Prerequisites
- **Container-First**: In this repository, Python is executed inside the Docker container `home-assistant-tests`. Never assume host Python or host dependencies exist.
- **CLI Runner**: Always use `.\tools\run_dashboard_cli.ps1 <subcommand>` (e.g. `validate`, `to-json`, `extract`, `replace-view`, `build-transform`).
- **MCP Tool**: Use `ha_mcp` tools:
  - `ha_config_get_dashboard(url_path="<path>")`: Fetches live configuration, views, and `config_hash`.
  - `ha_get_skill_guide(file='references/dashboard-guide.md')`: Retrieves `BestPracticeKey` for mandatory acknowledgment.
  - `ha_config_set_dashboard(url_path="<path>", config_hash="<hash>", BestPracticeKey="<key>", python_transform=...)`: Applies targeted transformations.

---

## 2. Dashboard Update Workflow

```
+-------------------------------------------------------+
| 1. Edit Local Dashboard YAML (e.g. dashboards/*.yaml) |
+-------------------------------------------------------+
                           |
                           v
+-------------------------------------------------------+
| 2. Validate YAML via Container CLI                    |
|    .\tools\run_dashboard_cli.ps1 validate <file.yaml> |
+-------------------------------------------------------+
                           |
                           v
+-------------------------------------------------------+
| 3. Query Live Dashboard & Best Practice Key           |
|    - ha_config_get_dashboard(url_path=...)            |
|    - ha_get_skill_guide('references/dashboard-guide') |
+-------------------------------------------------------+
                           |
                           v
+-------------------------------------------------------+
| 4. Perform Update via ha_config_set_dashboard         |
|    - Prefer targeted python_transform                 |
|    - Or section/view substitution                     |
+-------------------------------------------------------+
                           |
                           v
+-------------------------------------------------------+
| 5. Verify Post-Write State & Render Paths             |
+-------------------------------------------------------+
```

---

## 3. Tool Usage (`tools/run_dashboard_cli.ps1`)

### Syntax
```powershell
.\tools\run_dashboard_cli.ps1 <subcommand> [arguments...]
```

### Subcommands
1. **`validate <yaml_path>`**
   Checks YAML syntax, ensures required Lovelace structure (views, templates, cards), and reports view count.
   ```powershell
   .\tools\run_dashboard_cli.ps1 validate dashboards/kiosk.yaml
   ```

2. **`to-json <yaml_path> [--output <json_path>]`**
   Converts a YAML dashboard cleanly into JSON without formatting or encoding errors.
   ```powershell
   .\tools\run_dashboard_cli.ps1 to-json dashboards/kiosk.yaml --output dashboards/kiosk.json
   ```

3. **`extract <yaml_path> --view <path_or_index> [--output <json_path>]`**
   Extracts a single view definition as JSON.
   ```powershell
   .\tools\run_dashboard_cli.ps1 extract dashboards/kiosk.yaml --view energie
   ```

4. **`extract <yaml_path> --template <template_name> [--output <json_path>]`**
   Extracts a button-card template definition as JSON.
   ```powershell
   .\tools\run_dashboard_cli.ps1 extract dashboards/kiosk.yaml --template energy_flow_section
   ```

5. **`build-transform <yaml_path> --view <path_or_index> [--output <script_path>]`**
   Generates a Python transform script snippet to replace a specific view in storage-mode dashboards.

---

## 4. Best Practices for `ha_config_set_dashboard`

1. **Targeted Python Transforms over Full Replacement**:
   Home Assistant dashboards (especially large ones like `kiosk.yaml` > 170 KB) can fail or time out if replaced in bulk. Use `python_transform` with `config.get(...)` and direct mutations.
2. **Forbidden AST Syntax in `python_transform`**:
   The AST validator blocks certain Python language features:
   - **NO `try / except` blocks**: Use `isinstance(...)`, `in`, and `.get()` checks instead.
   - **NO Multiline base64 block strings**: Avoid embedding massive base64 strings across lines, which can trigger string literal syntax errors.
   - **NO `import` statements**: The transform script executes in a restricted sandbox.
3. **Always Pass `BestPracticeKey`**:
   Retrieve the current key before updating:
   ```json
   {
     "BestPracticeKey": "I-HAVE-READ-THE-BEST-PRACTICES-GUIDE-...",
     "config_hash": "<current_hash>",
     "url_path": "<dashboard_url_path>",
     "python_transform": "..."
   }
   ```
4. **Post-Write Verification**:
   Inspect `write_committed: true` and `post_write_verified: true` in the response to confirm successful persistence to `.storage/lovelace.<url_path>`.
