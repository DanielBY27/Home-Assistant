---
name: ha-system-update-check
description: Comprehensive Home Assistant system update audit and compatibility check. Verifies live system versions and active components via ha_mcp, inspects logs for deprecations/warnings, queries memory Knowledge Graph for version jumps, checks online changelogs for breaking changes, analyzes dashboard and blueprint compatibility, runs local test suites, and updates the persistent Knowledge Graph with new versions and component relations.
---

# Home Assistant System Update & Compatibility Checker

This skill executes a systematic post-update or pre-update health and compatibility audit for Home Assistant. It analyzes live runtime status, evaluates log warnings and deprecations, checks online release changelogs for breaking changes, inspects Lovelace dashboards (`dashboards/`) and automation blueprints (`blueprints/`), executes the local Docker test suite, and synchronizes the persistent Knowledge Graph (`memory` MCP server) with current versions and component relationships.

---

## Architecture & Integration Context

- **MCP Server (`ha_mcp`):**
  - Live system health, versions, and repairs (`ha_get_system_health`).
  - Active integration inventory (`ha_get_integration`).
  - System and error logs (`ha_get_logs`).
  - Dashboard resources and helpers (`ha_config_list_dashboard_resources`, `ha_config_list_helpers`).
- **MCP Server (`memory`):**
  - Persistent record of Home Assistant Core, OS, Supervisor, and Python versions in `system:homeassistant`.
  - Stored baseline of active components and integrations with relational graph linkages (`system:homeassistant` -> `INCLUDES` -> `service:...`).
  - Historical version track to automatically detect version jumps (e.g. `2026.10.4` -> `2026.11.0`).
- **Release Changelog Research:**
  - Official Home Assistant release blog (e.g., `https://www.home-assistant.io/blog/YYYY/MM/DD/release-YYYYMM/`) queried via web search to identify backward-incompatible changes and new features.
- **Dashboards (`dashboards/`):**
  - Audits card types in `dashboards/kiosk.yaml` against core changes (e.g., custom card compatibility, new sections, badge architecture, naming conventions).
- **Blueprints & Testing Suite (`blueprints/automation/`, `tests/`):**
  - Validates Jinja2 template patterns (e.g., migration from `friendly_name` attribute to `entity_name()`).
  - Mandatory local Docker test verification via `.\tests\run_tests.ps1` whenever blueprints are modified.

---

## 8-Phase Audit & Synchronization Workflow

```mermaid
flowchart TD
    P1["Phase 1: Query Live Environment (ha_mcp)"] --> P2["Phase 2: Log & Deprecation Inspection (ha_mcp)"]
    P2 --> P3["Phase 3: Knowledge Graph Query & Version Delta (memory)"]
    P3 --> P4["Phase 4: Changelog & Breaking Changes Research (Web)"]
    P4 --> P5["Phase 5: Dashboard & Card Audit (dashboards/)"]
    P5 --> P6["Phase 6: Blueprint Audit & Local Docker Tests"]
    P6 --> P7["Phase 7: Action Plan & Interactive User Feedback"]
    P7 --> P8["Phase 8: Memory & Git Synchronization"]
```

---

### Phase 1: Query Live Environment & Active Components (`ha_mcp`)

1. **System Health & Versions:**
   Execute `ha_get_system_health` with parameters:
   ```json
   // Tool: ha_get_system_health
   {
     "include": "repairs,config_check,dead_entities"
   }
   ```
   Extract:
   - Core Version (`health_info.data.homeassistant.info.version`, e.g. `core-2026.11.0`)
   - OS Version (`health_info.data.hassio.info.host_os`, e.g. `Home Assistant OS 18.4`)
   - Supervisor Version (`health_info.data.hassio.info.supervisor_version`, e.g. `supervisor-2026.10.5`)
   - Python Version (`health_info.data.homeassistant.info.python_version`, e.g. `3.14.10`)
   - Installed Add-ons (`health_info.data.hassio.info.installed_addons`)
   - Active Repairs and issues (`repairs.issues`)

2. **Active Integrations:**
   Execute `ha_get_integration`:
   ```json
   // Tool: ha_get_integration
   {}
   ```
   Compile a list of active domains and integration titles (e.g. `kostal_plenticore`, `solcast_solar`, `tibber`, `speedport`, `matter`, `zha`, `marketplace`, `goecharger_api2`, etc.).

---

### Phase 2: Live Log & Deprecation Inspection (`ha_mcp`)

Query structured system logs to detect runtime warnings, startup failures, or upcoming deprecations:
```json
// Tool: ha_get_logs
{
  "source": "system"
}
```
Optionally query structured error logs:
```json
// Tool: ha_get_logs
{
  "source": "error_log",
  "structured": true
}
```

Scan for:
1. **Upcoming Breaking Changes & Deprecations:** E.g., custom integrations lacking `DeviceInfo` for `ScannerEntity` (like `speedport`).
2. **Trigger Initialization Warnings:** Missing entities during startup (e.g. `sensor.p_deferrable*` waiting for first EMHASS optimization run).
3. **Slow Integration Setups:** Integrations taking >10 seconds to load.
4. **Streaming & Media Errors:** WebRTC/RTSP stream dropouts or connection issues (e.g. `go2rtc`, `stream`).

---

### Phase 3: Knowledge Graph Query & Version Delta Discovery (`memory` MCP)

1. **Retrieve Stored Baseline:**
   Query the `memory` MCP server:
   ```json
   // Tool: open_nodes
   {
     "names": ["system:homeassistant"]
   }
   ```
2. **Determine Version Jump:**
   - Compare the live Core version with the last recorded Core version in `memory` observations (e.g., previous: `2026.10.4` -> current: `2026.11.0`).
   - If `system:homeassistant` does not exist yet, create it as the baseline.
3. **Component Baseline Comparison:**
   - Cross-reference live active integrations from Phase 1 against components stored in `memory`.
   - Identify:
     - Newly installed integrations.
     - Removed or disabled integrations.
     - Integrations with state warnings (e.g. `setup_retry`).

---

### Phase 4: Changelog & Breaking Changes Research (Web & Official Blog)

1. **Formulate Release Blog Query:**
   For a detected release (e.g. `2026.11`), search the web for official release notes:
   - Target URL format: `https://www.home-assistant.io/blog/YYYY/MM/DD/release-YYYYMM/`
   - Search query: `"Home Assistant" "YYYY.MM" "release notes" OR "breaking changes"`
2. **Analyze Impacts on Repository Stack:**
   - **Core Architecture Shifts:** E.g., HACS migration to native Marketplace, entity display name composition changes.
   - **Template & Jinja2 Changes:** Deprecation of attributes like `friendly_name` in favor of functions (`entity_name()`, `device_name()`, `area_name()`).
   - **Platform-Specific Breaking Changes:** Check release notes specifically for active components (`kostal_plenticore`, `tibber`, `solcast_solar`, `matter`, `zha`, `goecharger_api2`, `homematicip_local`, `roborock`, `fully_kiosk`).
   - **New Features:** Identify new core features, helper types, or dashboard improvements that could simplify existing custom scripts or configurations.

---

### Phase 5: Dashboard & Card Compatibility Audit (`dashboards/`)

1. **Scan Dashboard Configurations:**
   Analyze `dashboards/kiosk.yaml` and any secondary dashboards:
   - Extract used card types (e.g., `custom:button-card`, `custom:decluttering-card`, `custom:apexcharts-card`, `grid`, `thermostat`, `map`, etc.).
2. **Verify Registered Dashboard Resources:**
   Execute `ha_config_list_dashboard_resources` to ensure all required custom card resources are loaded and up to date.
3. **Check for Incompatibilities & Optimization Potential:**
   - Did any core frontend change affect custom card rendering?
   - Can complex custom card stacks be simplified using native Core features (such as Sections layout, native badges, or new core controls)?
   - Are card labels impacted by dynamic entity naming?

---

### Phase 6: Blueprint & Automation Compatibility & Local Docker Tests

1. **Static Blueprint Inspection (`blueprints/automation/`):**
   - Review Jinja2 templates in `emhass_basic.yaml`, `emhass_basic_trigger.yaml`, `room_control.yaml`, and `emhass_modbus_writer.yaml`.
   - Verify compatibility with updated Home Assistant Core template filters and functions.
2. **Execute Local Docker Container Tests:**
   If any blueprint, script, or configuration template is modified, **always run the local test suite**:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\tests\run_tests.ps1
   ```
   *Rule: Tests must pass 100% inside Docker before applying changes.*

---

### Phase 7: Action Plan & Interactive User Feedback

Compile a structured Markdown report presented to the user in **German** (Deutsch):

1. **Version Delta Summary:**
   - Previous version vs. Current version (Core, OS, Supervisor, Python).
2. **Component Status & Anomalies:**
   - Newly added, changed, or retired integrations.
   - Active warnings and deprecations from live system logs (e.g. `speedport` ScannerEntity deprecation).
3. **Breaking Changes & Required Adjustments:**
   - Relevant breaking changes from the official release blog.
   - Blueprint and template compatibility status, confirmed by local test runs.
4. **Dashboard Analysis & Optimization Opportunities:**
   - Status of custom cards in `dashboards/kiosk.yaml`.
   - Recommendations for UI improvements or simplifications via newly introduced Core features.
5. **Interactive User Prompt:**
   Prompt the user directly in German:
   > *„Ist Ihnen im täglichen Betrieb oder auf den Dashboards seit dem Update etwas aufgefallen, das nicht mehr funktioniert oder sich anders verhält?“*

---

### Phase 8: Memory & Git Synchronization

1. **Update Knowledge Graph (`memory` MCP):**
   - **Record / Update `system:homeassistant`:**
     ```json
     // Tool: create_entities or add_observations
     {
       "entities": [
         {
           "name": "system:homeassistant",
           "entityType": "Service",
           "observations": [
             "Home Assistant Core version: 2026.11.0 (upgraded from 2026.10.4).",
             "Home Assistant OS: 18.4, Supervisor: 2026.10.5, Python: 3.14.10.",
             "Last system update checked on 2026-11-06.",
             "Marketplace (formerly HACS) integrated natively into Core 2026.11.0."
           ]
         }
       ]
     }
     ```
   - **Record Active Components & Integrations:**
     Store entities for active integrations (e.g. `service:kostal_plenticore`, `service:speedport`, `service:matter`, etc.) if not already present.
   - **Establish Relational Linkages:**
     ```json
     // Tool: create_relations
     {
       "relations": [
         {
           "from": "system:homeassistant",
           "to": "service:kostal_plenticore",
           "relationType": "INCLUDES"
         },
         {
           "from": "skill:ha-system-update-check",
           "to": "system:homeassistant",
           "relationType": "MONITORS"
         }
       ]
     }
     ```
2. **Update Repository Documentation:**
   - Update `AGENTS.md` (Software Environment & Mandatory Skill Catalog).
   - Update `README.md` if user-facing skills or blueprints are impacted.
3. **Git Commit:**
   Follow Conventional Commits explaining the WHY:
   ```bash
   git add .agents/skills/ha-system-update-check/ AGENTS.md README.md
   git commit -m "feat(skills): add ha-system-update-check skill and sync HA 2026.11.0 environment"
   ```
