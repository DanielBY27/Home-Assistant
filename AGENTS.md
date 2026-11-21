# Agent Instructions & Project Context — Home Assistant & EMHASS

This document provides the unified, authoritative guidelines, system context, coding conventions, architectural rules, tool priorities, and testing workflows for all AI coding assistants (including **Claude**, **Cline**, and **Gemini / Antigravity**) working in this repository.

Apply these instructions in **EVERY** chat session in this workspace without being asked.

---

## 1. Core Directives & Universal Rules

### Security & Secrets Guardrail (CRITICAL / NON-NEGOTIABLE)
- **Zero Secret Read / Write Access**: **NEVER** read, inspect, extract, print, or modify passwords, API tokens, credentials, or sensitive configuration files on Home Assistant (such as `/config/secrets.yaml`, `.storage/*` auth tokens, or environment variables) — neither via **SSH**, **SFTP/SCP**, nor **`ha_mcp`**.
- **Mandatory User Handoff**: Whenever a task requires adding, reading, updating, or verifying a secret or credential, **stop immediately and instruct the user to perform those steps manually**, providing a concise, clear step-by-step guide in German (e.g., which key name to add to `secrets.yaml` and how to reference it via `!secret <key_name>`).

### Communication & Language
- **Code & Configuration**: All configuration labels, entity aliases, descriptions, code comments, commit messages, and log messages in YAML, Python, and JSON files **must be written in English** for consistency and open-source compatibility.
- **Chat Responses**: All conversational responses, explanations, and questions to the user **must be in German (Deutsch)**.
- **Markdown Links**: Always use relative markdown links (e.g., `./` or `../`), never absolute local paths (`file:///...` or `C:/...`).
- **README Maintenance**: Keep the root `README.md` and relevant subfolder READMEs in sync whenever blueprints, inputs, sensors, or automation architectures are modified or added.
- **Knowledge Graph First & Sync**: Always query the persistent Knowledge Graph (`search_nodes`, `open_nodes`) *before* reading extensive directories or YAML files. Whenever a file is added, modified, or deleted in the Git repository, update the Knowledge Graph (`create_entities`, `create_relations`, `add_observations`, `delete_entities`) to maintain accurate context.

### Mandatory Skill Catalog (`.agents/skills/`)
Before performing tasks in specific domains, review and apply the corresponding persistent skill instructions from `.agents/skills/*/SKILL.md`:
- `emhass-develop`: EMHASS architecture, blueprints, deferrable loads, battery/SoC logic.
- `emhass-update`: Safe update procedure for the EMHASS add-on with automated backup and verification.
- `ha-dashboard-update`: Safe inspection, validation, conversion, and live update workflow for Lovelace dashboards via container-first tooling (`tools/run_dashboard_cli.ps1`) and ha_mcp.
- `ha-develop`: General repository and Home Assistant development guidelines.
- `ha-system-health`: Deep health checks, orphaned entities, broken cards, database bloat.
- `ha-system-update-check`: Comprehensive update and compatibility check across versions, changelogs, live logs, dashboards, blueprints, and persistent knowledge graph.
- `publish-release`: 8-phase interactive release workflow (branch `develop` → `main`).
- `solcast-update`: Solcast forecast synchronization and intelligent damp factor calculation.

---

## 2. System Environment & Hardware Context

### Software Environment
- **Home Assistant Core**: `2026.11.0` (upgraded from `2026.10.4`)
- **Home Assistant Supervisor**: `2026.10.5`
- **Operating System (HAOS)**: `18.4`
- **Frontend Version**: `20261104.0`
- **Python Runtime**: `3.14.10`
- **EMHASS Integration**: `v0.18.8` (Energy Management Optimization for Home Assistant)
  - Add-on slug: `5b918bf2_emhass`
  - Internal API port: `5000`
  - Config folder: `/share`

### Integrated Services & Hardware
1. **Energy Management (EMHASS)**:
   - Optimizes grid import/export tariffs, home battery charging, and deferrable loads using linear programming and Solcast forecasts.
2. **Solar and Battery System**:
   - Inverter: **Kostal Plenticore** (integrated via Home Assistant Kostal integration).
   - Battery: **BYD Battery Storage** (18 kWh capacity, managed dynamically via Modbus TCP).
   - Forecasts: **Solcast PV Forecast** integration.
   - **Crucial Solar Power Rule**: Real PV production is strictly `sensor.scb_dc1_power + sensor.scb_dc2_power`. **Never** use `sensor.scb_solar_power` (that entity includes battery discharge power!).
   - **Battery Floor & Dynamic Min SoC**: Hardware floor is strictly `10%` (20% recovery hysteresis removed to prevent forced grid import). Dynamic minimum SoC is controlled via `number.scb_battery_min_soc` in alignment with the EMHASS battery plan (holding residual capacity at night for expensive morning peaks).
3. **Electric Vehicle Charging**:
   - Wallbox: **go-e Charger 11kW**.
   - Integration: `go-e APIv2 Connect` (HACS).
4. **Smart Home Devices & Deferrable Loads**:
   - Managed Loads: **Dishwasher**, **Tumble Dryer**, **Washing Machine**, **Water Boiler** (PV surplus heating).
   - Connected via Zigbee smart plugs/switches with active power measurement.
5. **Climate and Shutters**:
   - Room Control (`room_control.yaml`) manages roller shutters and heating/cooling based on window sensors, occupancy trackers, and solar azimuth/elevation.
6. **Frontend**:
   - Main Kiosk: Running on a **T65 Tablet** in kiosk mode utilizing the `kiosk-mode` HACS extension.
   - Must remain lightweight and responsive across tablet, mobile phones, and desktop screens.

---

## 3. Core Control Logic & Architecture

The system operates as a centralized **Hub-and-Spoke** model for energy management:

### 1. Centralized EMHASS Flow (`emhass_basic.yaml`)
- Acts as the central "brain." It is the **only** blueprint permitted to invoke REST API calls to the EMHASS add-on.
- Every 5 minutes, it reads deferrable load configurations from their respective `input_text` JSON helpers, queries current battery State of Charge (SoC) and PV forecasts, and dispatches the optimization payload to EMHASS.
- EMHASS returns an optimized schedule which publishes plan states to Home Assistant sensors (`sensor.p_deferrable0` through `sensor.p_deferrable5`).

### 2. State-Based Deferrable Load Lifecycle (`emhass_basic_trigger*.yaml`)
Each deferrable load automation (satellite) follows a strict state machine:
- **`done` (Idle)**: Device cycle is finished or inactive. Power switch is typically OFF.
- **`wait` (Scheduled / Armed)**: Device is armed (physically loaded/turned on or scheduled). Controller requests an energy slot from EMHASS.
- **`running` (Active)**: EMHASS allocates power (`sensor.p_deferrableX > 0`). The controller activates the physical switch.
- **`force` (Manual Override)**: Bypasses optimizer scheduling to run immediately. For the wallbox, overrides support discrete charging levels (`force-6` to `force-16` A).
- **`surplus` (Wallbox only)**: Direct dynamic PV surplus charging.

### 3. Inverter Modbus SoC Management (`emhass_modbus_writer.yaml`)
- Prevents the home battery from discharging into the EV or water heater when charging during cheap grid tariff periods.
- The controller dynamically raises the minimum battery State of Charge floor (`number.scb_battery_min_soc`) via Modbus TCP during active import/charging windows and resets it to `10%` when finished.

---

## 4. Entity Conventions & Data Schemas

### Standard Entity Naming Pattern
| Entity Type | Pattern / Example | Description |
| :--- | :--- | :--- |
| **Status Helper** | `input_select.[device]_emhass_status` | Options: `done`, `wait`, `running`, `force` (Wallbox: `surplus`, `force-6`..`force-16`). |
| **JSON Helper** | `input_text.[device]_emhass_json` | Serialized JSON state payload for the deferrable load. |
| **Optimizer Sensor** | `sensor.p_deferrable[0..5]` | Read-only power sensor generated by EMHASS (e.g. `sensor.p_deferrable0`). |
| **Power Sensor** | `sensor.[device]_leistung` | Physical energy/power monitoring sensor (instantaneous Watts). |
| **Average/Stop Sensor** | `sensor.[device]statistik10` | 10-minute average power sensor for completion/stop detection. |

### JSON Helper Payload Structure (`input_text.[device]_emhass_json`)
```json
{
  "po": 1000,    // Nominal power in Watts (W)
  "ho": 1.5,     // Operating hours (h)
  "st": 0,       // Earliest start timestep (index)
  "et": 12,      // Latest end timestep (index)
  "se": false,   // Semi-continuous load (bool)
  "si": true,    // Single constant block (bool)
  "mp": 200,     // Minimum power in Watts (W)
  "pe": 0,       // Startup penalty score
  "us": "done",  // Status state matching the select helper ("done"|"wait"|"running"|"force")
  "ss": 0        // Plan start timestamp (epoch or 0)
}
```

---

## 5. Development & Coding Standards

### Editor & Formatting Rules ([.editorconfig](./.editorconfig))
- **Indentation**: 2 spaces (no tabs) for YAML and JSON.
- **Line Endings**: LF (`\n`).
- **Encoding**: UTF-8.
- **Whitespace**: Trim trailing whitespace and ensure a final newline at EOF.

### Jinja2 Template Guidelines
- **Type Safety & Explicit Defaults**: Always specify explicit fallback defaults for casting filters:
  - `| int(0)` or `| float(0.0)` rather than bare `| int` or `| float`.
  - `| bool(false)` for booleans.
  - Use `default(..., true)` when evaluating strings that could be empty or `None`.
- **State Snapshotting**: At the start of automation action blocks, capture states in a read-only `snapshot` dictionary variable (`from_json` / JSON structure) to guarantee consistent evaluation across conditions and subsequent actions.
- **Native Logic over Templates**: Prefer native Home Assistant triggers and conditions over complex Jinja2 expressions where possible.
- **Built-in Filters**: Use standard Home Assistant filters (`from_json`, `to_json`, `as_datetime`, `as_local`, `combine`).

---

## 6. Tool Priority & Access Hierarchy

When interacting with Home Assistant, follow this strict tool priority:

1. **`ha_mcp` (Primary)**:
   - Always prefer `ha_mcp` tools over SSH for inspecting live entity states, evaluating Jinja2 templates (`ha_eval_template`), reading logs (`ha_get_logs`), querying health diagnostics (`ha_get_system_health`), and updating automations, scripts, helpers, or scenes.
2. **Blueprint Transfer (SFTP / SCP / `ha_manage_blueprints`)**:
   - Blueprint YAML files must be transferred via SFTP/SCP or `ha_manage_blueprints`. Note: The standard SSH `admin` user on Home Assistant OS has restricted write permissions on `/config/blueprints/`.
3. **SSH (`ssh homeassistant`)**:
   - Pre-configured alias `ssh homeassistant` in `~/.ssh/config`.
   - Use SSH for OS-level diagnostics, container inspection, SQLite database queries, or running helper scripts (`tools/run_system_health.ps1`).
   - **Strict Security Prohibition**: Never use SSH, SFTP, or `ha_mcp` to access `/config/secrets.yaml` or any other credential files; always delegate secret management to the user with a brief step-by-step instruction.
4. **Git Repository (Single Source of Truth)**:
   - Changes are developed, tested, and validated locally in the Git repository before deploying to Home Assistant.

---

## 7. Testing & Bugfixing Workflow (Local Docker Container-First / TDD)

To ensure consistency across workstations without host dependencies:
- **Zero Host Python Dependency**: All tests, linters, and validations run inside local Docker containers.
- **Execution**: Always verify Docker availability (`docker info`), then run:
  ```powershell
  .\tests\run_tests.ps1
  ```
- **Test-Driven Bugfixing (TDD Cycle)**:
  1. **Reproduce First**: Add or update a scenario in `tests/scenarios/` that reproduces the bug.
  2. **Confirm Failure**: Run `.\tests\run_tests.ps1` to ensure the test fails as expected.
  3. **Implement Fix**: Modify the blueprint or logic.
  4. **Verify Green**: Run `.\tests\run_tests.ps1` to ensure all existing and new tests pass.

---

## 8. Git Commit Rules (Focus on the "WHY")

Commit messages must explain **WHY** a change was made rather than merely describing what was changed:
- **Language**: English only.
- **Format**: Use Conventional Commits (`feat:`, `fix:`, `refactor:`, `docs:`, `chore:`).
- **Context & Motivation**: State the problem solved, root cause, or architectural rationale.
- **Examples**:
  - *Good*: `fix(wallbox): defer EV charging to cheap grid hours in winter when solar forecast cannot meet demand`
  - *Bad*: `update goe_pv_surplus_enabled template in blueprint`

---

## 9. Continuous Skill Maintenance

The persistent skill instruction files under `.agents/skills/` are the knowledge base for autonomous execution:
- **Mandatory Synchronization**: Whenever an architecture, blueprint input, helper entity, integration API, or control flow changes, update the relevant `.agents/skills/*/SKILL.md` in the exact same changeset.
- **Token Efficiency**: Keep skill files concise, focused, structured, and actionable.

---

## 10. Persistent Knowledge Graph Management (MCP Server Memory)

A persistent knowledge graph MCP server (`mcp/memory`) runs containerized via Docker and stores the project knowledge in `.mcp/memory/data/memory.json`.

### 1. Pre-Read / Knowledge-Graph-First Workflow
- **Consult Knowledge Graph First**: Before reading extensive directories, large YAML bundles, or exploring unknown components from scratch, query the knowledge graph (`search_nodes`, `open_nodes`, or `read_graph`).
- Use the knowledge graph to quickly determine component roles, entity IDs, relationships, blueprint inputs, and architectural constraints with minimal token consumption.

### 2. Mandatory Synchronization on File Changes & Git Updates
- **Continuous Graph Updates**: Whenever any file is added, modified, or removed in the Git repository (e.g. blueprints, dashboards, sensors, tools, test scenarios, or skills):
  - Record or update corresponding entities (`create_entities`, `add_observations`).
  - Capture or update interactions and dependencies (`create_relations`).
  - Remove deprecated components (`delete_entities`, `delete_relations`).
- **Standard Knowledge Block**:
  - Always maintain semantic accuracy: entity names should match canonical paths or entity IDs (e.g., `blueprints/automation/emhass_basic.yaml`, `sensor.p_deferrable0`, `dashboards/kiosk.yaml`).
  - Observations must summarize purpose, key triggers/inputs, hardware associations, and constraints.

### 3. Knowledge Graph Entity Schema
- **Entity Types**:
  - `Blueprint`: Automation blueprints (e.g. `blueprints/automation/emhass_basic.yaml`, `blueprints/automation/room_control.yaml`).
  - `Dashboard`: Lovelace dashboard configs (e.g. `dashboards/kiosk.yaml`).
  - `Skill`: Persistent agent skills (`.agents/skills/*/SKILL.md`).
  - `Hardware`: Physical hardware devices (Kostal Plenticore, BYD Battery, go-e Charger, smart plugs, household appliances).
  - `Service`: Core services and integrations (EMHASS, Solcast, Modbus TCP, Kostal, go-e APIv2).
  - `Helper`: State, text, and select helpers (`input_text.*_emhass_json`, `input_select.*_emhass_status`, `input_boolean.*`).
  - `Sensor`: Physical measurement sensors (instantaneous power `sensor.*_leistung`, energy counters `sensor.*_energy`, inverter string telemetry `sensor.scb_dc1_power`, battery SoC `sensor.scb_battery_soc`, grid import/export).
  - `BinarySensor`: Binary state and presence detectors (plug state `binary_sensor.goe_*_car_0`, door/window contacts `binary_sensor.window_*`, occupancy, sun elevation `sun.sun`).
  - `TemplateSensor`: Virtual, composite, and calculated helper sensors (e.g. EV trigger `sensor.emhass_go_echarger_trigger`, house base load `sensor.emhass_config_home_power_no_var_loads`, 10-minute average sensors `sensor.*statistik10`, battery deficit Wh calculations).
  - `DeferrableSensor`: EMHASS optimizer plan allocation sensors (`sensor.p_deferrable0` through `sensor.p_deferrable5`, `sensor.p_batt_forecast`, `sensor.p_grid_forecast`).
  - `Tool`: Operational scripts (`tools/ha_system_health.py`, `tools/sync_solcast_from_ha.ps1`).
  - `Documentation`: Repository guides (`README.md`, `PROJECT_STRUCTURE.md`, `AGENTS.md`).
- **Standard Relation Types**:
  - `MEASURES`: Sensor or BinarySensor measures physical state, power, or telemetry of a `Hardware` device (e.g. `sensor.dishwasher_leistung` MEASURES `Dishwasher`).
  - `DERIVED_FROM`: TemplateSensor is calculated from or aggregates one or more source `Sensor` or `BinarySensor` entities (e.g. `sensor.emhass_config_home_power_no_var_loads` DERIVED_FROM `sensor.scb_home_power_from_grid`).
  - `CONTROLS`: Automation/Blueprint controls hardware or entity state (e.g. switch on/off, `number.scb_battery_min_soc`, `number.goe_297534_amp`).
  - `MONITORS`: Automation/Blueprint observes sensor data, power readings, or device status for triggers/conditions.
  - `TRIGGERS`: Sensor or BinarySensor state change or threshold triggers an Automation/Blueprint (e.g. `binary_sensor.goe_297534_car_0` TRIGGERS `automation.emhass_deferrable_load_controller_for_go_echarger`).
  - `PROVIDES_DATA_TO`: Supplies forecast, plan, tariff, or telemetry data (e.g. `sensor.solcast_pv_forecast_prognose_heute` PROVIDES_DATA_TO `EMHASS`, or `sensor.p_deferrable0` PROVIDES_DATA_TO `emhass_basic_trigger.yaml`).
  - `DISPATCHES_TO`: Initiates REST, Modbus, or API commands (e.g. `emhass_basic.yaml` DISPATCHES_TO `EMHASS`).
  - `FEEDS_INTO`: Sensor data is consumed as an input parameter, JSON payload attribute, or template variable by an Automation or Helper.
  - `DEPENDS_ON`: Requires specific sensors, helpers, or packages.
  - `DOCUMENTED_IN`: Connects components to relevant README or documentation files.
