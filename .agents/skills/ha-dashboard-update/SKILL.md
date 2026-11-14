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
- **CLI Runner**: Always run `.\tools\run_dashboard_cli.ps1 <subcommand>` (e.g. `validate`, `diff`, `to-json`, `extract`, `build-transform`).
  - *Note on PowerShell/Docker*: Run with `BypassSandbox: true` if terminal permissions block the local Docker pipe `//./pipe/docker_engine`.
  - *Temporary Files*: Always save intermediate JSON/diff exports inside `tests/*.tmp.json` (covered by `.gitignore`) rather than outside the repository or in `.gemini`.
- **MCP Tool**: Use `ha_mcp` tools:
  - `ha_config_get_dashboard(list_only=True)`: Lists all storage dashboards and their `url_path` (e.g. `dashboard-kiosk`).
  - `ha_config_get_dashboard(url_path="<path>")`: Fetches live configuration, views, and `config_hash`.
  - `ha_get_skill_guide(file='references/dashboard-guide.md')`: Retrieves `BestPracticeKey` for mandatory acknowledgment.
  - `ha_config_set_dashboard(url_path="<path>", config_hash="<hash>", BestPracticeKey="<key>", MandatoryBPS=false, python_transform=...)`: Applies targeted transformations.

---

## 2. Dashboard Update Workflow

```
+-------------------------------------------------------+
| 1. Edit Local Dashboard YAML (e.g. dashboards/*.yaml) |
+-------------------------------------------------------+
                           |
                           v
+-------------------------------------------------------+
| 2. Validate YAML & Duplicates via Container CLI       |
|    .\tools\run_dashboard_cli.ps1 validate <file.yaml> |
|      --strict                                         |
+-------------------------------------------------------+
                           |
                           v
+-------------------------------------------------------+
| 3. Compare with Live HA Configuration (Diff)          |
|    - Fetch live JSON via ha_config_get_dashboard      |
|    - Save to tests/live_export.tmp.json               |
|    - Run .\tools\run_dashboard_cli.ps1 diff           |
|        <file.yaml> --live-json tests/live_export...   |
+-------------------------------------------------------+
                           |
                           v
+-------------------------------------------------------+
| 4. Generate Target Transform (AST-safe, ASCII-escaped)|
|    .\tools\run_dashboard_cli.ps1 build-transform      |
|      <file.yaml> [--view <name> | --sections ...]     |
+-------------------------------------------------------+
                           |
                           v
+-------------------------------------------------------+
| 5. Perform Update via ha_config_set_dashboard         |
|    - Pass python_transform and MandatoryBPS=false     |
+-------------------------------------------------------+
                           |
                           v
+-------------------------------------------------------+
| 6. Verify Post-Write State & Clean Temporary Files    |
|    - Confirm render_paths & config_hash               |
|    - Re-run diff to guarantee 100% synchronization    |
|    - Remove tests/*.tmp.json                          |
+-------------------------------------------------------+
```

---

## 3. Tool Usage (`tools/run_dashboard_cli.ps1`)

### Syntax
```powershell
.\tools\run_dashboard_cli.ps1 <subcommand> [arguments...]
```

### Subcommands
1. **`validate <yaml_path> [--strict]`**
   Checks YAML syntax, ensures required Lovelace structure (views, templates, cards), scans for duplicate popup hashes across views, and reports unique popups. With `--strict`, fails with an exit code if duplicate popup hashes exist.
   ```powershell
   .\tools\run_dashboard_cli.ps1 validate dashboards/kiosk.yaml --strict
   ```

2. **`diff <yaml_path> --live-json <live_export.json>`**
   Compares local Git YAML configuration with the live Home Assistant JSON export. Identifies missing/extra views, popup mismatches per view, and missing/extra button-card templates.
   ```powershell
   .\tools\run_dashboard_cli.ps1 diff dashboards/kiosk.yaml --live-json tests/live_kiosk.tmp.json
   ```

3. **`extract <yaml_path> (--view <path_or_idx> | --template <name> | --path <dot.path>) [--output <file>] [--yaml] [--pretty]`**
   Extracts a single view definition, button-card template, or arbitrary path as JSON or YAML.
   ```powershell
   # Extract by view path
   .\tools\run_dashboard_cli.ps1 extract dashboards/kiosk.yaml --view energie
   # Extract by view index
   .\tools\run_dashboard_cli.ps1 extract dashboards/kiosk.yaml --view 0
   # Extract button-card template
   .\tools\run_dashboard_cli.ps1 extract dashboards/kiosk.yaml --template energy_flow_section
   # Extract arbitrary dot path
   .\tools\run_dashboard_cli.ps1 extract dashboards/kiosk.yaml --path "views.0.cards.0.custom_fields.main"
   ```

4. **`build-transform <yaml_path> (--view <path_or_idx> | --template <name> | --sections <dot_paths...> | --full) [--output <file>]`**
   Generates a pure, AST-compliant `python_transform` snippet for `ha_config_set_dashboard` with full ASCII-escaping (`\uXXXX`) to prevent pipe encoding errors across Windows and Docker.
   ```powershell
   # Target a specific view by name
   .\tools\run_dashboard_cli.ps1 build-transform dashboards/kiosk.yaml --view wohnzimmer

   # Target a specific nested card or section
   .\tools\run_dashboard_cli.ps1 build-transform dashboards/kiosk.yaml --sections "views.0.cards.0.custom_fields.main.card.cards.6"
   ```

5. **`to-json <yaml_path> [--section <dot.path>] [--pretty] [-o <output.json>]`**
   Converts a YAML dashboard cleanly into JSON without formatting or encoding errors.

6. **`from-json <json_path> [-o <target.yaml>]`**
   Converts a JSON dashboard config back to YAML.

---

## 4. Best Practices for `ha_config_set_dashboard` & Token Efficiency

1. **Popup Deduplication Rule**:
   - Lovelace hashes (`#appliance-dishwasher`, `#energy-battery`) resolve globally in the browser.
   - Popups must exist **only once** (on View 0 / Home). Never duplicate pop-up cards into secondary views (e.g., Energie). Run `validate --strict` to detect accidental duplicates.
2. **Fallback on Dashboard Update Issues (Immediate Stop Directive)**:
   - If any errors, AST validation failures, timeouts, discrepancies, or anomalies occur during an automated dashboard update, the agent **MUST IMMEDIATELY STOP** all automated deployment attempts. Do not make further attempts to push or transform the dashboard.
   - Immediately instruct the user to update the dashboard manually in their browser via:
     `http://homeassistant.local:8123/dashboard-kiosk/home?disable_km`
   - **Crucial**: The `?disable_km` query parameter temporarily disables `kiosk-mode`, making the top-right three-dot menu accessible. The user can then select `Edit dashboard` -> `Raw configuration editor` (Raw-Konfigurationseditor) and overwrite the entire contents via copy & paste from the local YAML file.
3. **Targeted Python Transforms over Full Replacement**:
   Home Assistant dashboards (especially large ones like `kiosk.yaml` > 170 KB) can fail or time out if replaced in bulk. Use `python_transform` with targeted assignments (generated via `build-transform`). For views with numerous cards, update specific card indices directly.
3. **Forbidden AST Syntax in `python_transform`**:
   The AST validator blocks certain Python language features:
   - **NO `import` statements**: The transform executes in a restricted sandbox (`import` throws `Forbidden node type: Import`).
   - **NO `try / except` blocks**: Use `isinstance(...)`, `in`, and `.get()` checks instead.
   - **Pure object literals**: Rely on `_ascii_repr()` literals produced by `build-transform`.
4. **Always Pass `MandatoryBPS=false` After First Call**:
   To avoid receiving the ~20 KB markdown reference guide in tool output repeatedly, include `"MandatoryBPS": false` on subsequent write calls.
5. **Correct Dashboard URL Path**:
   Check `ha_config_get_dashboard(list_only=True)`. The Kiosk dashboard URL path in Home Assistant is `dashboard-kiosk` (not `kiosk`).
6. **Always Pass `BestPracticeKey`**:
   Retrieve the current hourly key before updating:
   ```json
   {
     "BestPracticeKey": "I-HAVE-READ-THE-BEST-PRACTICES-GUIDE-...",
     "MandatoryBPS": false,
     "config_hash": "<current_hash>",
     "url_path": "dashboard-kiosk",
     "python_transform": "..."
   }
   ```
7. **Post-Write Verification**:
   Inspect `write_committed: true` and `post_write_verified: true` in the response to confirm successful persistence to `.storage/lovelace.<url_path>`.
