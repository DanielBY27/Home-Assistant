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
  - Template sensor classifying the current Tibber gross electricity price (`sensor.tibber27a_strompreis`) into `LOW_COST`, `MODERATE`, or `HIGH_COST`, aligned with the EMHASS plan (`sensor.p_batt_forecast` / `sensor.p_pv_forecast`). Rules in order: invalid price or price > `max_price_limit = 0.60` -> `HIGH_COST`; smoothed price <= `fix_cheap_price = 0.30` -> `LOW_COST`; EMHASS plans a grid charge (`-p_batt - p_pv >= 500 W`, same threshold as the Kostal controller) in the current or next slot -> `MODERATE`; EMHASS plans a discharge (`p_batt >= 500 W`) in the current slot -> `HIGH_COST`; hold case: smoothed price <= today's average * (1 + `above_avg_ratio = 0.03`) -> `MODERATE`; otherwise `HIGH_COST`.
  - Smoothing: mean of the current slot +- `window_slots = 2` slots of `sensor.tibber_rohdaten_cache.price_data` (matched by timestamp, truncated at the cache edges). The average uses only today's slots, so tomorrow's prices (added to the cache at ~13:03) do not shift it. Stale or empty cache: current price and the Tibber `avg_price` attribute. EMHASS sensors unavailable: price rules only. Backtest 18.-21.12.2026: 2-4 tier changes per day, no change pair within 60 min.
  - The cache is a trigger-based template sensor in `/config/custom_template.yaml` (not in this repo): `tibber.get_prices` hourly at xx:03 and on HA start for today 00:00 to +2 days, so it never contains past days.
  - History: the former 25 % spread band with hysteresis and a 0.10 EUR/kWh minimum spread kept the tier on `HIGH_COST` on 2026-12-20/21 (spread 9.5 ct) and blocked the planned EMHASS night grid charge.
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
