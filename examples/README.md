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
   - [emhass_kostal_min_soc_controller.yaml](./blueprints/emhass_kostal_min_soc_controller.yaml) instantiates [emhass_kostal_min_soc_controller.yaml](../blueprints/automation/emhass_kostal_min_soc_controller.yaml) for dynamic minimum SoC control, `Winter Mode Step 1` floor protection, and optional force-charging time windows.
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
* **[energy_price_tier.yaml](./sensors/energy_price_tier.yaml)**:
  - Template sensor classifying the current Tibber gross electricity price (`sensor.tibber27a_strompreis`) into `LOW_COST`, `MODERATE`, or `HIGH_COST` using a 24h rolling window (`now - 15m` to `now + 24h`) over `sensor.tibber_rohdaten_cache.price_data`.
  - Constants: `fix_cheap_price = 0.30` EUR/kWh (always `LOW_COST`), `max_price_limit = 0.60` EUR/kWh (always `HIGH_COST`), `max_position_ratio = 0.25` (lowest 25% of price spread = `MODERATE`), `min_window_slots = 48` (12h minimum rolling-window coverage; falls back to full cached `price_data`, then sensor `min_price`/`max_price`). Invalid/unavailable prices and zero spread conservatively return `HIGH_COST`.
  - Anti-flapping: a hysteresis band around the 25% limit (`hysteresis_ratio = 0.05` of the spread, at least `hysteresis_min_eur = 0.005` EUR/kWh) based on the previous tier (`this.state`). A previous `LOW_COST`/`MODERATE` stays `MODERATE` up to limit + band, a previous `HIGH_COST` becomes `MODERATE` only at limit - band (unknown previous state uses the plain limit). `min_moderate_spread = 0.10` EUR/kWh: below this window spread `MODERATE` is disabled because a grid charge would not cover the ~11% round-trip losses (`LOW_COST` is not affected). The hard limits `fix_cheap_price`/`max_price_limit` ignore the previous tier.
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
