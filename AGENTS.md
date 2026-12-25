# Agent Instructions & Project Context — Home Assistant & EMHASS

Authoritative guidelines for all AI coding assistants (**Claude**, **Cline**, **Gemini / Antigravity**) in this workspace. Apply these rules in **EVERY** session.

---

## 1. Core Directives & Guardrails

### Security & Secrets Guardrail (CRITICAL / NON-NEGOTIABLE)
- **Zero Secret Read / Write Access**: **NEVER** read, inspect, extract, print, or modify passwords, API tokens, credentials, or sensitive configuration files on Home Assistant (`/config/secrets.yaml`, `.storage/*` auth tokens, environment variables) — neither via **SSH**, **SFTP/SCP**, nor **`home_assistant`**.
- **Mandatory User Handoff**: Whenever a task requires adding, reading, updating, or verifying a secret or credential, **stop immediately and instruct the user to perform those steps manually** with a concise step-by-step guide in German (e.g., which key to add to `secrets.yaml` and how to reference it via `!secret <key_name>`).

### Task Workflow (MANDATORY)
- **No implementation without a task document in `.agents/tasks/`** (short form for small changes). Read and apply [`task-workflow`](./.agents/skills/task-workflow/SKILL.md) before changing anything in this repository or on Home Assistant.
- **Exempt**: procedure skills listed there (e.g. `publish-release`, `emhass-update`), questions, and analyses without changes.
- After writing the document, stop and ask the user to start the implementation in a fresh session (`/clear`).
- Role agents (`developer`, `tester`, `documentation`, `deployment`) follow their own instructions and do not start this workflow again.

### Communication & Documentation
- **Code & Commits**: All configuration labels, entity aliases, descriptions, comments, and commit messages in YAML, Python, and JSON files **must be in English**.
- **Documents & Reports**: New task documents, agent reports, log files, and Markdown files **must be in English** (only exception: `task-template.de.md`).
- **Chat Responses**: All conversational responses, explanations, and questions to the user **must be in German (Deutsch)**.
- **Markdown Links**: Always use relative markdown links (`./` or `../`), never absolute local paths (`file:///...` or `C:/...`).
- **README & Skill Maintenance**: Keep `README.md`, subfolder READMEs, and editable `.agents/skills/*/SKILL.md` files in sync whenever blueprints, inputs, sensors, or architectures change.

### Non-Negotiable Hardware & Architecture Rules
*(Detailed software versions, hardware inventory, and entity IDs live in the `memory` Knowledge Graph; EMHASS state machines and JSON schemas live in [`emhass-develop`](./.agents/skills/emhass-develop/SKILL.md)).*
- **Crucial Solar Power Rule**: Real PV production on Kostal Plenticore is strictly `sensor.scb_dc1_power + sensor.scb_dc2_power`. **Never** use `sensor.scb_solar_power` (includes battery discharge power!).
- **Battery Hardware Floor**: Strictly `10%` (`number.scb_battery_min_soc` dynamically controlled by EMHASS/Kostal controller).
- **Centralized EMHASS Brain**: Only [`blueprints/automation/emhass_basic.yaml`](./blueprints/automation/emhass_basic.yaml) may invoke REST API calls to the EMHASS add-on.
- **Fallback on Dashboard Update Issues (Immediate Stop Directive)**: If any errors, AST validation failures, timeouts, or anomalies occur during an automated dashboard update (`ha_config_set_dashboard`), **IMMEDIATELY STOP** all automated deployment attempts and instruct the user to update manually via `http://homeassistant.local:8123/dashboard-kiosk/home?disable_km` (`?disable_km` disables `kiosk-mode` to expose the Raw Configuration Editor).

---

## 2. Mandatory Skill Catalog

Before performing domain-specific tasks, read and apply the matching skill:

### Read-Only Git Submodule Skills (STRICTLY DO NOT EDIT)
- **`home-assistant-best-practices`** ([`.agents/submodules/homeassistant-ai-skills/skills/home-assistant-best-practices/SKILL.md`](./.agents/submodules/homeassistant-ai-skills/skills/home-assistant-best-practices/SKILL.md), registered via [`.agents/skills.json`](./.agents/skills.json)): General Home Assistant best practices (native triggers/conditions, helpers, safe refactoring, blueprints, dashboards).
- **`ha-bubble-dashboard`** ([`.agents/skills/ha-bubble-card/SKILL.md`](./.agents/skills/ha-bubble-card/SKILL.md)): Bubble Card v3.x, Streamline Card, Sidebar Card, Mushroom chips, CSS theme architecture, and Lovelace troubleshooting.
> **Submodule & Python Execution Rule**: Both skills above are integrated as **Read-Only Git Submodules** — never modify files inside them. Any Python scripts (from `tools/` or from these submodules) **cannot** be run on the host OS directly; they must be executed inside the local Docker container via `.\tools\run_python.ps1 <script.py> [args...]` or directly on Home Assistant over SSH via `.\tools\run_python.ps1 -Ssh <script.py> [args...]`.

### Repository-Managed Skills (`.agents/skills/`)
- [`emhass-develop`](./.agents/skills/emhass-develop/SKILL.md): EMHASS architecture, blueprints, deferrable load state machine, JSON payload schema, go-eCharger logic, and Kostal battery/SoC control.
- [`emhass-update`](./.agents/skills/emhass-update/SKILL.md): Safe 13-step update procedure for the EMHASS add-on with backup and trace verification.
- [`ha-dashboard-update`](./.agents/skills/ha-dashboard-update/SKILL.md): Kiosk dashboard validation, diffing, AST-safe transform generation (`tools/dashboard_cli.py`), and the Immediate Stop Directive.
- [`ha-system-health`](./.agents/skills/ha-system-health/SKILL.md): Deep health, dead entity, SQLite database bloat (60-day EMHASS retention), and post-update compatibility check.
- [`publish-release`](./.agents/skills/publish-release/SKILL.md): Interactive 8-phase release workflow (`develop` → `main`).
- [`task-workflow`](./.agents/skills/task-workflow/SKILL.md): Mandatory task document, role agents ([`.claude/agents/`](./.claude/agents/)), delegation, loop, approval and cost rules.

---

## 3. Tool Priority, Python Execution & Testing

### Tool Access Hierarchy
1. **`home_assistant` (Primary)**: Live entity states, Jinja2 evaluation (`ha_eval_template`), logs (`ha_get_logs`), system health (`ha_get_system_health`), and updating automations, scripts, helpers, scenes, or dashboards.
2. **Blueprint Transfer**: Use `ha_manage_blueprints` or `scp` (`admin` SSH user lacks direct write permissions on `/config/blueprints/`).
3. **Python Script Runner ([`tools/run_python.ps1`](./tools/run_python.ps1))**:
   - **Local Docker Container (Default)**: Runs scripts inside `home-assistant-tests` with zero host Python dependency:
     ```powershell
     .\tools\run_python.ps1 <path/to/script.py> [arguments...]
     ```
   - **Remote Home Assistant via SSH (`-Ssh`)**: Streams scripts to `ssh homeassistant "python3 - ..."` when direct `/homeassistant` or SQLite DB access is required:
     ```powershell
     .\tools\run_python.ps1 -Ssh tools/ha_system_health.py
     ```
4. **SSH (`ssh homeassistant`)**: Pre-configured alias in `~/.ssh/config` for OS/container diagnostics.

### Coding Standards, Local Docker TDD & Git Commits
- **Formatting ([`.editorconfig`](./.editorconfig))**: 2 spaces indentation, LF (`\n`), UTF-8, final newline.
- **Project Jinja2 Rules**: Always provide explicit defaults (`| int(0)`, `| float(0.0)`, `| bool(false)`, `default(..., true)`). Capture states in a read-only `snapshot` dictionary variable at the start of automation action blocks.
- **Docker-First TDD**: Verify Docker (`docker info`), reproduce bugs in `tests/scenarios/`, confirm failure, implement fix, and verify green via:
  ```powershell
  .\tests\run_tests.ps1
  ```
- **Git Commits (Focus on "WHY")**: Use English Conventional Commits (`feat:`, `fix:`, `refactor:`, `docs:`, `chore:`) explaining **why** the change was needed, not just what changed.

---

## 4. Persistent Knowledge Graph (`mcp/memory`)

Stored in [`.docker/data/memory/memory.json`](./.docker/data/memory/memory.json) (see [`.docker/data/memory/README.md`](./.docker/data/memory/README.md)), served by the central MCP hub (`http://localhost:8080/servers/memory/sse`).
- **Knowledge-Graph-First**: Always query `search_nodes` or `open_nodes` *before* scanning directories or large YAML files to retrieve entity IDs, system versions (`system:homeassistant`), release version targets (`release_version_targets`), and component relations.
- **No `.agents/tasks/` Entries (STRICT)**: **NEVER** store entities, relations, or observations referencing documents in `.agents/tasks/` or any subdirectory (e.g. `.agents/tasks/archive/`) in the Knowledge Graph. Task plans are transient work items; if any stale entries referencing `.agents/tasks/` are found, delete them immediately.
- **Mandatory Sync on Changes**: Whenever files, skills, tools, or entities are added, modified, or deleted in Git, update the Knowledge Graph (`create_entities`, `add_observations`, `create_relations`, `delete_entities`) in the same changeset.
- **Canonical Schema**:
  - *Entity Types*: `Blueprint`, `Dashboard`, `Skill`, `Hardware`, `Service`, `Helper`, `Sensor`, `BinarySensor`, `TemplateSensor`, `DeferrableSensor`, `Tool`, `Documentation`, `Automation`.
  - *Relation Types*: `MEASURES`, `DERIVED_FROM`, `CONTROLS`, `MONITORS`, `TRIGGERS`, `PROVIDES_DATA_TO`, `DISPATCHES_TO`, `FEEDS_INTO`, `DEPENDS_ON`, `DOCUMENTED_IN`, `INCLUDES`.
