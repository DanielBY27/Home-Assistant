# Module: System Configuration Templates & Examples

This directory contains concrete configuration examples, virtual sensors, and helper automations that connect physical devices to our Blueprint logic.

## Folder Contents

* **[examples/blueprints/](./blueprints)**: Instantiations of the YAML blueprints for our active appliances (e.g. Dishwasher, Tumble Dryer, Wallbox, and Room Controls).
* **[examples/sensors/](./sensors)**: Template sensors configured as HA helpers (e.g. battery grid import, EV charger triggers).
* **[examples/automation/](./automation)**: Independent automations, such as the Kostal min SoC controller.

---

## Blueprint Configurations

The files in [examples/blueprints/](./blueprints) instantiate the core templates defined in [blueprints/automation/](../blueprints/automation):

1. **EMHASS Basic**:
   - [emhass_basic_blueprint.yaml](./blueprints/emhass_basic_blueprint.yaml) links directly to [emhass_basic.yaml](../blueprints/automation/emhass_basic.yaml).
2. **Deferrable Loads**:
   - [emhass_basic_trigger_dishwasher.yaml](./blueprints/emhass_basic_trigger_dishwasher.yaml), [washing_machine](./blueprints/emhass_basic_trigger_washing_machine.yaml), [tumble_dryer](./blueprints/emhass_basic_trigger_tumble_dryer.yaml), and [water_boiler](./blueprints/emhass_basic_trigger_water_boiler.yaml) instantiate [emhass_basic_trigger.yaml](../blueprints/automation/emhass_basic_trigger.yaml).
3. **EV Wallbox**:
   - [emhass_basic_trigger_go_echarger.yaml](./blueprints/emhass_basic_trigger_go_echarger.yaml) instantiates [emhass_basic_trigger.yaml](../blueprints/automation/emhass_basic_trigger.yaml) with `device_type: "go-e"`.
4. **Kostal Min SoC Controller**:
   - [emhass_kostal_min_soc_controller.yaml](./blueprints/emhass_kostal_min_soc_controller.yaml) instantiates [emhass_kostal_min_soc_controller.yaml](../blueprints/automation/emhass_kostal_min_soc_controller.yaml) for dynamic minimum SoC control, active `Winter Mode Step 1` recovery charging, optional force-charging time windows, and charging and battery hold rules per price tier and month (`low_cost_*`, `moderate_*`, `high_cost_*`).
5. **Modbus Write**:
   - [emhass_modbuss_writer_pv_battery.yaml](./blueprints/emhass_modbuss_writer_pv_battery.yaml) instantiates [emhass_modbus_writer.yaml](../blueprints/automation/emhass_modbus_writer.yaml) with start/stop template conditions to control grid charging of the PV battery.
6. **Room Control**:
   - Room-specific control files (e.g. [parents](./blueprints/room_control_parents.yaml), [simon](./blueprints/room_control_simon.yaml)) instantiate [room_control.yaml](../blueprints/automation/room_control.yaml).

---

## Virtual Template Sensors (`examples/sensors/`)

To support EMHASS optimization and household resource tracking, the system utilizes virtual sensors configured as template helpers:
* **[emhass_go-echarger_trigger.yaml](./sensors/emhass_go-echarger_trigger.yaml)**:
  - Template sensor acting as the trigger indicator for the EV Wallbox.
* **[emhass_config_home_power_no_var_loads.yaml](./sensors/emhass_config_home_power_no_var_loads.yaml)**:
  - Template sensor calculating base household load excluding variable deferrable appliances for EMHASS ML forecasting.
* **[custom_template_energy_price_tier.yaml](./custom_template_energy_price_tier.yaml)** (`sensor.energy_price_tier`):
  - Custom YAML template sensor (**not** a UI template helper, because it exposes several attributes). Copy it to `/config/` (scp) and include it in `configuration.yaml` with `template energy_price_tier: !include custom_template_energy_price_tier.yaml` (the suffix avoids a duplicate `template:` key next to an existing `template: !include`); it replaces the former helper file `sensors/energy_price_tier.yaml`.
  - Classifies the current EMHASS price `sensor.unit_load_cost` into `LOW_COST`, `MODERATE`, or `HIGH_COST` using the discharge break-even price: `break_even = min_forecast_price / eta_total + weight_battery_discharge` with `eta_total = 0.944 * 0.944 * 0.965 * 0.965` (battery charge/discharge and inverter AC/DC efficiency, keep in sync with the EMHASS inputs of [emhass_basic_blueprint.yaml](./blueprints/emhass_basic_blueprint.yaml)) and `weight_battery_discharge = 0.02`. Price below `low_cost_threshold_eur = 0.30` -> `LOW_COST` (checked first, so a very low forecast minimum can never block grid charging below the threshold); otherwise price above break-even -> `HIGH_COST`; otherwise `MODERATE`. Constants live once in the `variables:` block (rendered at config load, `template.reload` after changes); the sensor is `unavailable` without a numeric price and at least one numeric forecast price. `unit_load_cost_forecasts` is the EMHASS forecast horizon.
  - Attributes (diagnostics/dashboard only): `current_price_ct`, `min_forecast_price_ct`, `break_even_price_ct`, `distance_to_break_even_ct`, `total_efficiency_pct`, `weight_battery_discharge`, `low_cost_threshold_eur`.
  - Consumers (Kostal min SoC controller, Modbus writer, kiosk dashboard) read only the state. Tests: `tests/test_energy_price_tier.py`.
* **[pv_forecast_next_24h_emhass.yaml](./sensors/pv_forecast_next_24h_emhass.yaml)**:
  - Template sensor (kWh) summing the `forecasts` attribute of `sensor.p_pv_forecast` (96 steps x 15 min = 24 h horizon, `sum * 0.25 / 1000`). Shown as "Prognose bis +24 h" in the kiosk dashboard solar popups, replacing the former Solcast today/tomorrow rows.
* **[pv_forecast_remaining_today_emhass.yaml](./sensors/pv_forecast_remaining_today_emhass.yaml)**:
  - Template sensor (kWh) summing the `sensor.p_pv_forecast` `forecasts` steps whose `date` is today (remaining PV until midnight). Used by the Kostal min SoC controller (`pv_forecast_remaining_today_sensor`) and the go-eCharger surplus example, replacing the Solcast remaining-today sensor. Create it as a template helper in HA.
* **[total_water_usage.yaml](./sensors/total_water_usage.yaml)**:
  - Template sensor calculating total household water consumption from Grünbeck Softliq softened water volume and measured blending hardness.

---

## Maintenance Guidelines

When modifying a device's physical hardware or changing its integration platform:
1. Update its helper sensors in `examples/sensors/` to match the new hardware state/attributes.
2. Update the corresponding blueprint configuration inside `examples/blueprints/` with the new entity IDs.
3. Test changes using the Python testing scripts located in the `tests/` directory.
