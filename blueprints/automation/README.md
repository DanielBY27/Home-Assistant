# Module: Blueprints & Core Automations

This module contains the reusable Home Assistant Blueprint templates that define the automation logic for energy management (EMHASS) and room climate control.

## Module Overview

The Blueprints are divided into two main categories:
1. **EMHASS Energy Optimization Suite**: Dynamically schedules energy-intensive home appliances (deferrable loads) based on solar forecasts and grid tariff costs.
2. **Room Control**: Automates shutters and heating/cooling based on window states, presence, and solar position.

---

## File Structure & Dependencies

All files in this module are located in [blueprints/automation/](./).

### Core Blueprints
* **[emhass_basic.yaml](./emhass_basic.yaml)**:
  - The central manager ("brain") that communicates with the EMHASS add-on.
  - *Dependencies*: Requires a REST command in your Home Assistant configuration (see [Step 2 of Setup](../../README.md#2-configure-home-assistant-rest-command)).
  - *Configuration*: Sends only runtime data (`soc_init`, `soc_final`, price and PV forecasts, deferrable load values, ML fit parameters) and never writes the EMHASS configuration, which is maintained in the EMHASS web UI (reference copy [examples/emhass.json](../../examples/emhass.json)).
  - *Runtime limits*: `emhass_config_battery_target_state_of_charge` (default `"0.35"`, number or template, sent as `soc_final`), `emhass_config_battery_minimum_state_of_charge` (default `0.1`, lower limit of `soc_init`) and `emhass_config_forecast_min_length` (default `300`, padding length of the forecast lists). Change the two SoC values together with `battery_target_state_of_charge` and `battery_minimum_state_of_charge` in the EMHASS configuration.
  - *Breaking change*: All configuration inputs, the save-config timer and the manual start option `save` were removed, except that the two SoC inputs above work again under their old names (as runtime values only). Check that the EMHASS configuration is complete before updating (see [EMHASS Configuration](../../README.md#5-emhass-configuration)).
  - *Examples*: Instantiated config at [emhass_basic_blueprint.yaml](../../examples/blueprints/emhass_basic_blueprint.yaml).
* **[emhass_basic_trigger.yaml](./emhass_basic_trigger.yaml)**:
  - The universal satellite controller for deferrable loads, managing both standard household appliances and EV wallboxes via the `device_type` selector (`standard` | `go-e`).
  - *Dependencies*: Requires one `input_text` JSON helper and one `input_select` status helper per device. In `go-e` mode, optionally links `go-e APIv2 Connect` entities.
  - *Examples*:
    - [emhass_basic_trigger_dishwasher.yaml](../../examples/blueprints/emhass_basic_trigger_dishwasher.yaml)
    - [emhass_basic_trigger_washing_machine.yaml](../../examples/blueprints/emhass_basic_trigger_washing_machine.yaml)
    - [emhass_basic_trigger_tumble_dryer.yaml](../../examples/blueprints/emhass_basic_trigger_tumble_dryer.yaml)
    - [emhass_basic_trigger_water_boiler.yaml](../../examples/blueprints/emhass_basic_trigger_water_boiler.yaml)
    - [emhass_basic_trigger_go_echarger.yaml](../../examples/blueprints/emhass_basic_trigger_go_echarger.yaml) (configured with `device_type: "go-e"`)
* **[emhass_kostal_min_soc_controller.yaml](./emhass_kostal_min_soc_controller.yaml)**:
  - Single source of truth for dynamic Kostal Plenticore `number.scb_battery_min_soc` and `input_select.pv_battery_emhass_status`. Supports EMHASS grid charging, opportunity charging, household load peak protection, active `Winter Mode Step 1` recovery charging (`WINTER_RECOVERY_CHARGE`, Cases A, B and D with target `winter_recovery_soc`), plan-based battery hold (`TARIFF_PEAK_PROTECT`), an unconditional discharge block (`FORCE_HOLD`), and an optional absolute force-charging time window (`FORCE_WINDOW_CHARGE`).
  - Grid charging, force window and battery hold are set separately per price tier (`low_cost_*`, `moderate_*`, `high_cost_*`), battery hold also per month (an empty month list means never). `min_hold_minutes` delays lowering the min SoC shortly after its last change. An invalid price tier never raises the min SoC (`TIER_UNAVAILABLE`).
  - *Breaking in `v202612-7`*: `allowed_charge_price_tiers`, `pv_dc1_power_sensor` and `pv_dc2_power_sensor` are replaced by the tier inputs and the `pv_power_sensors` list.
  - *Dependencies*: Kostal inverter sensors (`sensor.scb_battery_soc`, `sensor.scb_home_power`, `sensor.scb_energy_manager_state`), EMHASS forecasts, and `sensor.energy_price_tier`.
  - *Examples*: Instantiated config at [emhass_kostal_min_soc_controller.yaml](../../examples/blueprints/emhass_kostal_min_soc_controller.yaml).
* **[emhass_modbus_writer.yaml](./emhass_modbus_writer.yaml)**:
  - Periodically writes data values to Modbus TCP registers in a controlled while-loop (e.g. charging battery storage from grid via Kostal Plenticore register 1034), supporting an optional minimum iteration count (`modbus_config_min_loops`, default `0`) while allowed price tiers remain active.
  - *Trigger Config*: Evaluates customizable Jinja2 templates (`start_condition` and `stop_condition`) and updates an optional status helper (`input_status`).
  - *Examples*: Instantiated config at [emhass_modbuss_writer_pv_battery.yaml](../../examples/blueprints/emhass_modbuss_writer_pv_battery.yaml).
* **[room_control.yaml](./room_control.yaml)**:
  - Thermostat and shutter controller mapping rooms to presence sensors and window state.
  - *Examples*:
    - Parents: [room_control_parents.yaml](../../examples/blueprints/room_control_parents.yaml)
    - Kitchen: [room_control_kitchen.yaml](../../examples/blueprints/room_control_kitchen.yaml)
    - Kids rooms: [Simon](../../examples/blueprints/room_control_simon.yaml), [Stefan](../../examples/blueprints/room_control_stefan.yaml), [Lukas](../../examples/blueprints/room_control_lukas.yaml)

---

## Configuration & Specific Rules

### 1. The State Machine (`emhass_basic_trigger.yaml`)
Each load controller enforces state transitions using the `input_select` entity:
* **`done`**: Device is off and idle. The scheduler parameters are reset to 0 in EMHASS v0.17 payload to prevent phantom power scheduling.
* **`wait`**: Arming phase. Active power is requested from EMHASS.
* **`running`**: Started from `wait` when the EMHASS schedule assigns power (`sensor.p_deferrableX > 0`), or when the stop sensor is at or above its threshold. For a `switch` or `input_boolean` control entity, the stop sensor only counts while that entity is `on`, because it can still hold the consumption from before the switch-off. While a single constant load (`si: true`) runs, a published plan exists and the current plan slot is 0 W, only its remaining runtime is requested, starting now.
* **`force`**: Manual override to start the device immediately.

### 2. Jinja2 State Caching (The Snapshot Pattern)
To ensure atomic evaluations during the automation trigger phase, the blueprints declare a complex read-only local variable named `snapshot` in JSON format. All subsequent actions must read from this JSON rather than querying live states:
```yaml
snapshot: >
  {% set status_json = states(input_emhass_sensor | string) | from_json(default={}) %}
  ...
```

---

## Maintenance & Expansion

### Adding a New Deferrable Load
1. Create a helper pair: `input_text.[device_name]_emhass_json` and `input_select.[device_name]_emhass_status`.
2. Instantiate the blueprint: Create a new automation referencing `emhass_basic_trigger.yaml` (follow the dishwasher configuration as a template).
3. Link to the brain: Open the `emhass_basic` automation and add the new `input_text` JSON helper to the `list_emhass_deferrable_loads` parameter.

### Modifying Room Controls
Ensure that any new room configuration added to `examples/blueprints/` maps to a physical climate thermostat, presence sensor, and window sensor using the matching room control blueprint properties.
