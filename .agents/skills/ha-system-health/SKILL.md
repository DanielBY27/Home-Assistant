---
name: ha-system-health
description: Deep health, database bloat, and post-update compatibility check for Home Assistant. Audits repairs, logs, dead entities, orphaned references, SQLite recorder bloat (preserving 60-day EMHASS retention), breaking changes on version jumps, and syncs the persistent Knowledge Graph.
---

# Home Assistant System Health & Update Audit

Performs a non-destructive health, database bloat, and version-update compatibility audit across live Home Assistant (`home_assistant`), the OS filesystem/SQLite database (`tools/run_python.ps1 -Ssh`), local blueprints/dashboards, and the persistent Knowledge Graph (`memory` MCP).

---

## 1. Live Health, Versions & Log Audit (`home_assistant`)

1. **System Health, Repairs & Versions**:
   Call `ha_get_system_health(include="repairs,config_check,dead_entities")` and `ha_get_integration()`.
   - Check `config_check`, open `repairs.issues`, `stale_restored` dead entities, and `config_entry_orphans`.
   - Compare live Core/OS/Supervisor/Python versions against `system:homeassistant` in the `memory` Knowledge Graph (`open_nodes(names=["system:homeassistant"])`).
2. **Structured System Logs**:
   Call `ha_get_logs(source="system")` and `ha_get_logs(source="error_log", structured=true)`.
   - Flag startup trigger warnings, deprecations, slow integration setups (>10s), and custom component warnings.

---

## 2. Deep Config, Dashboard & Database Bloat Scan (SSH)

Run `tools/ha_system_health.py` directly on Home Assistant via `tools/run_python.ps1 -Ssh` (automatically passes local `examples/automation/ha_database_purge.yaml` as Base64 for sync verification):
```powershell
.\tools\run_python.ps1 -Ssh tools/ha_system_health.py
```
This script audits `/homeassistant` and `/homeassistant/home-assistant_v2.db` (`?mode=ro`):
- **Broken References**: Cross-checks all entities in `automations.yaml`, `scripts.yaml`, `.storage/lovelace.*`, and `.storage/person` against active registry and restore states.
- **Unused Custom Sensors**: Checks references for custom YAML/Modbus sensors across configs, dashboards, and `.storage/energy`.
- **Database Bloat & EMHASS 60-Day Retention**:
  - Lists top state-generating entities in `home-assistant_v2.db`.
  - Protects EMHASS ML Forecaster and Battery Identification sensors (`sensor.scb_sum_power_of_all_pv_dc_inputs`, `sensor.emhass_config_home_power_no_var_loads`, `sensor.scb_battery_power`, `sensor.scb_battery_soc`) which require `purge_keep_days >= 60`.
  - Flags high-volume `uncovered_bloat` entities not matched by `automation.ha_datenbank_purge` and verifies `"status": "in_sync"` with `examples/automation/ha_database_purge.yaml`.

---

## 3. Version Jump & Breaking Changes Check (When Core Version Changed)

If Step 1 detects a Home Assistant Core version jump compared to `system:homeassistant` in `memory`:
1. **Release Notes**: Search the web for `"Home Assistant" "YYYY.MM" "release notes" OR "breaking changes"` and check impacts on active integrations (`kostal_plenticore`, `solcast_solar`, `tibber`, `matter`, `zha`, `goecharger_api2`, `homematicip_local`, `roborock`).
2. **Dashboards & Blueprints**:
   - Check registered resources via `ha_config_list_dashboard_resources`.
   - Validate `dashboards/kiosk.yaml` (`.\tools\run_python.ps1 tools/dashboard_cli.py validate dashboards/kiosk.yaml --strict`) and run local Docker tests (`.\tests\run_tests.ps1`).
3. **Knowledge Graph Sync**:
   - Update `system:homeassistant` observations and component relations in `memory` MCP and commit updated `.docker/data/memory/memory.json`.

---

## 4. Diagnostic Summary Report (in German)

Present findings to the user in German categorized by:
1. 🚨 **Defekte Automationen & Dashboard-Referenzen**
2. 👻 **Verwaiste Registry-Entitäten (`stale_restored`) & ungenutzte Sensoren**
3. ⚠️ **Log-Warnungen, Deprecations & Breaking Changes (bei Versionssprung)**
4. 💾 **Datenbank-Bloat & Purge-Sync (`in_sync` + Schutz der 60-Tage EMHASS-Sensoren)**
5. 🛠️ **Empfohlene Maßnahmen** (keine destruktiven Löschungen ohne Rückfrage).
