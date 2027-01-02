# EMHASS Blueprint Control Suite

A modular Home Assistant automation suite designed to control, monitor, and optimize the **EMHASS** (Energy Management Optimization for Home Assistant) add-on.

> [!IMPORTANT]
> **Disclaimer**: This project is maintained for personal use and shared with the open-source community on an **"AS IS"** basis, without warranty of any kind. It is not affiliated with the official EMHASS project. Customizations for your specific hardware and tariffs may be necessary.

[![BuyMeCoffee][buymecoffeebadge]][buymecoffee] [![PayPal][paypalbadge]][paypal]

---

## Architecture Overview

The system operates on a centralized **Hub-and-Spoke** architecture that decouples mathematical optimization from physical device actuation:

```mermaid
graph TD
    subgraph Home Assistant Core
        HA["🏠 Home Assistant Core"]
        BASIC["⚙️ Basic Controller (Brain)"]
        LOAD_C["🔌 Deferrable Load Controller (Satellite)"]
    end

    EMHASS["🧠 EMHASS Add-on"]

    subgraph Hardware & Appliances
        DW["🧺 Dishwasher"]
        WH["💧 Water Heater"]
        BAT["🔋 BYD Battery Storage"]
        EV["🚗 go-eCharger EV Wallbox"]
    end

    HA --> BASIC
    BASIC -- REST API Payload --> EMHASS
    EMHASS -- Writes Optimized Plan --> HA

    LOAD_C -- Switches / Regulates --> DW
    LOAD_C -- Switches / Regulates --> WH
    LOAD_C -- Switches / Regulates --> BAT
    LOAD_C -- Switches / Regulates --> EV

    LOAD_C -- Publishes JSON Requirements --> BASIC

    style EMHASS fill:#00AA00,stroke:#333,stroke-width:2px,color:#fff
    style LOAD_C fill:#ffc,stroke:#333
```

1. **EMHASS Basic Automation Controller (`emhass_basic.yaml`)**:
   - The central "brain". Aggregates load requirements, queries battery SoC and solar forecasts, and dispatches optimization requests to the EMHASS add-on.
2. **EMHASS Deferrable Load Controller (`emhass_basic_trigger.yaml`)**:
   - The universal "satellite". One automation is created per device. Supports standard switchable appliances as well as the go-eCharger EV wallbox via `device_type: "standard" | "go-e"`.

---

## Hardware Stack

- **Inverter**: Kostal Plenticore (integrated via Kostal integration).
- **Home Storage**: BYD High-Voltage Battery (managed via Modbus TCP with dynamic minimum SoC floors).
- **EV Wallbox**: go-e Charger 11kW (integrated via `go-e APIv2 Connect`).
- **Solar Forecasting**: Solcast PV Forecast integration.
- **Household Appliances**: Dishwasher, Tumble Dryer, Washing Machine, and Water Boiler (Zigbee power monitoring smart plugs).
- **Kiosk Interface**: Wall-mounted tablet running a lightweight Lovelace dashboard ([kiosk.yaml](./dashboards/kiosk.yaml)).

---

## Key Features

- **Clear Split of Responsibilities**: The EMHASS configuration is maintained in the EMHASS web UI; Home Assistant controls the timers and sends only runtime data (see [EMHASS Configuration](#5-emhass-configuration)).
- **Dynamic Deferrable Loads**: Add or remove loads simply by maintaining standard `input_text` JSON helpers.
- **Robust State Machine**: Lifecycle control supporting `done`, `wait`, `running`, `force`, and `surplus` (EV charging).
- **Solar, Load Peak, Winter Recovery & Tariff Protection**: Intelligent battery management coordinating dynamic grid import windows, optional absolute force-charging time windows (`FORCE_WINDOW_CHARGE`), active Kostal `Winter Mode Step 1` recovery charging (`WINTER_RECOVERY_CHARGE`), battery holding along the EMHASS plan (`TARIFF_PEAK_PROTECT`: `min(ceil5(EMHASS SoC), current SoC)`), an optional unconditional discharge block (`FORCE_HOLD`), and household load peak protection (`LOAD_PEAK_PROTECT`). Grid charging, force window and battery hold are configurable per price tier (`LOW_COST`, `MODERATE`, `HIGH_COST`), battery hold also per month.

---

## Quick Setup Guide

### 1. Prerequisites
- **Home Assistant Core** configured with metric units and correct coordinates/timezone.
- **EMHASS Add-on** (port 5000, data folder `/share`).
- **Required Sensors**:
  - PV Irradiance Forecast (e.g. Solcast). EMHASS learns systematic deviations (shading, soiling, inverter limits) itself via `set_use_adjusted_pv` (trained on `sensor.p_pv_forecast` vs. real PV), so no additional Solcast dampening should be applied (keep Solcast dampening neutral at `1.0`). Solcast `pv_estimate` is the mean power in kW per 30 min and is passed to EMHASS as W (`* 1000`, two 15-min slots). Since the scaling fix of 2026-12-15 the history of `sensor.p_pv_forecast` mixes scales, so the model needs several weeks to retrain cleanly.
  - Battery State of Charge (SoC).
  - Real PV Production (W) — strictly `sensor.scb_dc1_power + sensor.scb_dc2_power` on Kostal systems.
  - Base Load Power (W) — house consumption excluding deferrable loads (see [template sensor example](./examples/sensors/emhass_config_home_power_no_var_loads.yaml)).

### 2. Configure Home Assistant REST Command
Add the communication endpoint to your `configuration.yaml` (or `rest_command.yaml` if split). Starting with EMHASS v0.18.10+, API requests require Bearer token authentication:
```yaml
rest_command:
  emhass_rest_command:
    url: '{{ protocol }}://{{ host }}:{{ port }}/{{ api }}'
    timeout: 59
    method: POST
    content_type: 'application/json'
    headers:
      Authorization: !secret emhass_api_token
    payload: '{{ payload }}'
```

Add your EMHASS API token to `secrets.yaml`:
```yaml
emhass_api_token: "Bearer <your_emhass_token_here>"
```
*(The token can be set in the EMHASS add-on configuration under `emhass_api_token`, or retrieved from the EMHASS Web UI under "API token").*

### 3. Create Device Helpers
For each deferrable load, create an `input_text` (JSON payload) and an `input_select` (status) helper:
- **`input_text.[device]_emhass_json`**: Max length 255, initial payload:
  `{"po":500,"ho":0.5,"st":0,"et":6,"se":false,"si":true,"mp":200,"pe":0,"us":"done","ss":0}`
- **`input_select.[device]_emhass_status`**: Options: `done`, `wait`, `running`, `force`, `surplus` (initial state `done`).

### 4. Install Blueprints
Import the blueprints into Home Assistant:

- **EMHASS Basic Controller**:
  [![Import Blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FDanielBY27%2FHome-Assistant%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Femhass_basic.yaml)
  *(Reference configuration: [emhass_basic_blueprint.yaml](./examples/blueprints/emhass_basic_blueprint.yaml))*

- **EMHASS Deferrable Load Controller**:
  [![Import Blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A//raw.githubusercontent.com/DanielBY27/Home-Assistant/refs/heads/main/blueprints/automation/emhass_basic_trigger.yaml)

- **Kostal Min SoC Controller (Optional)**:
  [![Import Blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A//raw.githubusercontent.com/DanielBY27/Home-Assistant/refs/heads/main/blueprints/automation/emhass_kostal_min_soc_controller.yaml)
  *(Reference configuration: [emhass_kostal_min_soc_controller.yaml](./examples/blueprints/emhass_kostal_min_soc_controller.yaml))*

- **Modbus SoC Writer (Optional)**:
  [![Import Blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A//raw.githubusercontent.com/DanielBY27/Home-Assistant/refs/heads/main/blueprints/automation/emhass_modbus_writer.yaml)

- **Room Control (Optional)**:
  [![Import Blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A//raw.githubusercontent.com/DanielBY27/Home-Assistant/refs/heads/main/blueprints/automation/room_control.yaml)

### 5. EMHASS Configuration

> [!WARNING]
> **Breaking change:** The EMHASS Basic Controller no longer writes the EMHASS configuration (`set-config`). All configuration inputs, the save-config timer and the manual start option `save` were removed. **Before you update the blueprint**, check in EMHASS that the configuration is complete (battery, inverter, PV, tariff, sensors, time step). Then remove the obsolete inputs from your automation. Exception: `emhass_config_battery_target_state_of_charge` and `emhass_config_battery_minimum_state_of_charge` work again under their old names, so keep them. They only affect the runtime values and are not written to the EMHASS configuration.

The configuration (battery, inverter, PV, tariff, sensors, time step) is maintained only in EMHASS. A reference copy of the live instance is in [examples/emhass.json](./examples/emhass.json).

**Changing the configuration:**
1. Edit it in the EMHASS web UI and save.
2. Update [examples/emhass.json](./examples/emhass.json) by hand (there is no automatic export).
3. If you edit `config.json` on Home Assistant directly instead (`/addon_configs/5b918bf2_emhass/config.json` over SSH), restart the EMHASS add-on.

**Saving in the UI form view resets some keys.** `model_type`, `var_model`, `sklearn_model`, `num_lags`, `split_date_delta`, `perform_backtest`, `data_path` and `deferrable_load_groups` have no form field, and the form view sends only form fields, so these keys silently return to their defaults. The JSON view keeps them. This is why the ML fit parameters stay in the blueprint input `emhass_config_mlforecaster_payload_overwrite`: the blueprint sends `num_lags: 100` (the EMHASS default of 48 is too small) and `perform_backtest` (Mondays), and the input adds or overrides values such as `sklearn_model` and `split_date_delta`. For `var_model`, EMHASS falls back to the configured load sensor when it finds its stock value.

**SoC limits and forecast length:** Three optional inputs of [emhass_basic.yaml](./blueprints/automation/emhass_basic.yaml) control runtime values. The blueprint still never writes the EMHASS configuration, so change the two SoC values in both places together.

| Input | Default | Meaning |
|---|---|---|
| `emhass_config_battery_target_state_of_charge` | `"0.35"` | Target SoC at the end of the horizon (0.0 - 1.0), a number or a Jinja2 template. Always sent as `soc_final`, because EMHASS otherwise uses `soc_init` as the final value and ignores `battery_target_state_of_charge`. Keep both at the same value. |
| `emhass_config_battery_minimum_state_of_charge` | `0.1` | Lower limit and fallback of `soc_init` (0.0 - 1.0). Must equal `battery_minimum_state_of_charge` in EMHASS, because a lower `soc_init` makes the optimization infeasible. |
| `emhass_config_forecast_min_length` | `300` | Shorter forecast lists are padded to this length. It must cover the EMHASS horizon: 300 covers 25 hours at 5-minute steps and 75 hours at 15-minute steps. Smaller steps or longer horizons need more. |

---

## Example Configurations

Working examples are located in [`examples/blueprints/`](./examples/blueprints/):
- **Household Appliances**: [Dishwasher](./examples/blueprints/emhass_basic_trigger_dishwasher.yaml), [Washing Machine](./examples/blueprints/emhass_basic_trigger_washing_machine.yaml), [Tumble Dryer](./examples/blueprints/emhass_basic_trigger_tumble_dryer.yaml)
- **Hot Water**: [Water Boiler PV Surplus](./examples/blueprints/emhass_basic_trigger_water_boiler.yaml)
- **EV Wallbox**: [go-e Charger](./examples/blueprints/emhass_basic_trigger_go_echarger.yaml)
- **Battery SoC Management**: [Kostal Modbus Writer](./examples/blueprints/emhass_modbuss_writer_pv_battery.yaml) and [Kostal Min SoC Controller](./examples/blueprints/emhass_kostal_min_soc_controller.yaml)

---

## AI Agents & Knowledge Graph Context

This repository utilizes a containerized persistent **Knowledge Graph** via the Model Context Protocol (`memory` server of the central MCP hub, stored in `.docker/data/memory/memory.json`).

AI coding assistants (Gemini / Antigravity, Claude, Cline) querying this repository are instructed to consult the Knowledge Graph (`search_nodes`, `open_nodes`) for fine-grained entity IDs, Modbus register mappings, and component relationships rather than scanning raw configuration files. Detailed instructions are maintained in [AGENTS.md](./AGENTS.md) and `.agents/skills/`.

Every change follows the [`task-workflow`](./.agents/skills/task-workflow/SKILL.md) skill: a task document first, then an orchestrator session that delegates to role agents ([`.claude/agents/`](./.claude/agents/)) with limited tools and paths. [`tools/session_cost.ps1`](./tools/session_cost.ps1) shows the token usage per agent.

---

## Central AI & MCP Docker Stack

All MCP servers (`memory`, `home_assistant`, `web_search`) run centrally in one Docker Compose stack in [`.docker/`](./.docker/). Clients (Claude Code, Antigravity) connect via SSE endpoints (`http://localhost:8080/servers/<name>/sse`) and never start their own MCP containers. Full setup and client configuration: [`.docker/README.md`](./.docker/README.md).

**Daily workflow:**
```powershell
.\.docker\docker-up.ps1     # start all 6 containers + health checks
.\.docker\docker-down.ps1   # stop the stack
```

| URL | Service |
| :--- | :--- |
| `http://localhost:3000` | Open WebUI (chat via LiteLLM `cheap-tasks`) |
| `http://localhost:3001` | AgentsView (session analytics) |
| `http://localhost:4000/ui` | LiteLLM Admin UI (cost & usage) |
| `http://localhost:8080` | MCP Hub (SSE endpoints `/servers/<name>/sse`) |
| `http://localhost:8081` | SearXNG (meta-search, JSON API) |

**Sync local agent sessions to AgentsView:** the container pushes sessions automatically (`--push-watch`). To trigger a one-shot push manually:
```powershell
docker exec ai-agentsview agentsview pg push
```

---

## Testing & Validation

All tests run in local Docker containers without host dependencies:
```powershell
.\tests\run_tests.ps1
```

For guidelines on adding new test scenarios, see [tests/README.md](./tests/README.md).

---

## Community & References

- [EMHASS Official Documentation](https://emhass.readthedocs.io/)
- [Solcast PV Forecast Integration](https://github.com/BJReplay/ha-solcast-solar)

[buymecoffee]: https://www.buymeacoffee.com/danielby27
[buymecoffeebadge]: https://img.shields.io/badge/buy%20me%20a-coffee-blue.svg?style=for-the-badge&logo=buymeacoffee&logoColor=ccc
[paypal]: https://paypal.me/DanielBladeck
[paypalbadge]: https://img.shields.io/badge/paypal-me-blue.svg?style=for-the-badge&logo=paypal&logoColor=ccc
