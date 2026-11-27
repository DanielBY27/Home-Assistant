# Project Structure

This document describes the directory structure of the Home Assistant and EMHASS automation project, detailing the roles of the blueprints, dashboards, examples, and test infrastructure, as well as their interactions.

## Directory Layout

```
Home-Assistant/
├── .editorconfig          # Editor formatting rules
├── .gitignore             # Git ignored files and directories
├── README.md              # Public repository documentation
├── emhass_config.json     # EMHASS add-on config values
├── prompt.txt             # Project history and development notes
│
├── blueprints/            # Home Assistant Blueprints
│   └── automation/
│       ├── README.md                              # Documentation for Blueprints module
│       ├── emhass_basic.yaml                     # Central EMHASS controller (the "brain")
│       ├── emhass_basic_trigger.yaml             # Generic deferrable load controller
│       ├── emhass_modbus_writer.yaml             # Modbus registers writer
│       └── room_control.yaml                     # Climate and shutter room automation
│
├── dashboards/            # Lovelace Dashboards
│   ├── README.md          # Documentation for Dashboards module
│   ├── kiosk.yaml         # Main responsive tablet/mobile dashboard
│   └── uebersicht.yaml    # General system overview dashboard
│
├── examples/              # Blueprints examples and helper entities
│   ├── README.md          # Documentation for Examples module
│   ├── automation/        # Initial automation concepts (e.g. database purge)
│   ├── blueprints/        # Yaml instantiations of the blueprints
│   └── sensors/           # Template helpers and virtual sensors
│
├── .mcp/                  # Model Context Protocol (MCP) servers
│   ├── google_workspace/  # Google Drive & Sheets MCP server
│   │   ├── Dockerfile     # Container definition for standalone MCP server
│   │   ├── requirements.txt
│   │   ├── pyproject.toml
│   │   ├── README.md
│   │   └── src/           # Implementation package (auth, drive, sheets, cli)
│   └── memory/            # Persistent Knowledge Graph MCP server
│       ├── Dockerfile     # Container definition based on mcp/memory
│       ├── README.md      # Documentation and usage guide
│       └── data/          # Persistent knowledge graph storage (memory.json)
│
├── .agents/               # AI Agent skills and read-only skill submodules
│   ├── skills.json        # Skill discovery path config for nested submodules
│   ├── skills/            # Workspace skills (emhass-*, ha-*, publish-release, solcast-update, ha-bubble-card submodule)
│   └── submodules/        # External skill repositories (homeassistant-ai-skills submodule)
│
├── tools/                 # Operational and maintenance scripts
│   ├── dashboard_cli.py       # Dashboard validation, diff, and transform CLI
│   ├── ha_system_health.py    # Health & SQLite bloat audit script
│   ├── run_google.ps1         # Runner for Google Workspace tools
│   ├── run_python.ps1         # Universal Python runner (local Docker or remote HA SSH)
│   └── sync_solcast_from_ha.ps1 # Solcast forecast sync script
│
└── tests/                 # Local test infrastructure (python-based)
    ├── Dockerfile         # Python environment for running tests
    ├── run_tests.ps1      # PowerShell runner script using Docker
    ├── ha_mock.py         # Mock environment for Home Assistant Jinja2 rendering
    ├── test_*.py          # Pytest files (dishwasher, wallbox, etc.)
    ├── mocks/             # Baseline entity states and config definitions
    └── scenarios/         # Data-driven JSON test cases for testing transitions
```

---

## Component Interaction

The system operates as a centralized Hub-and-Spoke model optimized for energy management:

```mermaid
graph TD
    subgraph Home Assistant Core
        BASIC["⚙️ Basic Automation Controller (emhass_basic.yaml)"]
        LOAD_DW["🔌 Dishwasher Trigger"]
        LOAD_EV["🔌 EV Charger Trigger"]
        REST["REST Command (emhass_rest_command with Bearer Auth)"]
        MODBUS["Modbus Writer (emhass_modbus_writer.yaml)"]
    end

    subgraph External Systems
        EMHASS["🧠 EMHASS Add-on"]
        INVERTER["🔋 Kostal Inverter"]
    end

    %% Basic Controller Flow
    BASIC -- 1. Triggers REST --> REST
    REST -- 2. API Request --> EMHASS
    EMHASS -- 3. Publishes Plan --> BASIC

    %% Load Controllers Flow
    LOAD_DW -- Writes state to helper --> BASIC
    LOAD_EV -- Writes state to helper --> BASIC
    
    %% Device Control
    BASIC -- Generates Plan Sensors --> LOAD_DW
    BASIC -- Generates Plan Sensors --> LOAD_EV

    %% Modbus
    LOAD_EV -. Triggers min SoC adjustment .-> MODBUS
    MODBUS -- Modbus TCP --> INVERTER
```

1. **EMHASS Basic Automation Controller (`emhass_basic.yaml`)**:
   - Acts as the central "brain." It is the **only** blueprint allowed to make API calls to the EMHASS add-on.
   - It reads the configurations of all active loads from their respective `input_text` JSON helpers, constructs a unified payload, and executes optimization runs.
   - It schedules periodic publish/optimization intervals (e.g. 5 minutes) and ML forecast tuning/training (daily).

2. **Deferrable Load Controller (`emhass_basic_trigger.yaml`)**:
   - Acts as "satellites." Each deferrable load (dishwasher, wallbox, water heater) has its own automation instance using the `device_type` selector (`standard` or `go-e`).
   - Maintains status (`done`, `wait`, `running`, `force`, `surplus`) and outputs a standardized JSON payload in an `input_text` helper consumed by the basic controller.
   - Reacts to optimized schedule sensors (`sensor.p_deferrableX`) to switch physical devices on/off.

3. **Modbus Writer (`emhass_modbus_writer.yaml`)**:
   - Writes directly to inverter Modbus registers (e.g. Kostal Plenticore) to set parameters like minimum battery State of Charge (`scb_battery_min_soc`) when grid charges or wallbox charges are active.

4. **Testing Infrastructure (`tests/`)**:
   - Uses data-driven JSON test cases under `scenarios/` combined with a custom Jinja2 interpreter in `ha_mock.py` to evaluate blueprint conditions and verify target status variables without requiring a running Home Assistant instance.
