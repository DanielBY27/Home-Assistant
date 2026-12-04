---
name: emhass-develop
description: Architectural and development guide for EMHASS energy management in Home Assistant, covering optimization modes, deferrable load scheduling, go-eCharger surplus vs grid charging logic, Kostal min SoC control, and battery automation synchronization.
---

# EMHASS Development & Architecture Guide

This skill documents the complete EMHASS setup, blueprint architectures, deferrable load state machines, go-eCharger EV charging logic, and battery optimization controllers in Home Assistant.

---

## 1. EMHASS Core Architecture & Optimization Config

- **Add-on Service:** Docker container managed by Supervisor (`slug: 5b918bf2_emhass`, REST port 5000).
- **API Token Authentication (EMHASS ≥v0.18.10):** All endpoints (except `/healthz`, `/login`, `/logout`) require `Authorization: Bearer <token>`. Configured via `headers: Authorization: !secret emhass_api_token` in `rest_command.emhass_rest_command` with `emhass_api_token: "Bearer <token>"` in `secrets.yaml`.
- **Diagnostic & Dry-Run API Endpoints (EMHASS ≥v0.18.7):**
  - `POST /api/v1/dry-run/<action>` (e.g., `/api/v1/dry-run/dayahead-optim`): Solves and returns the optimization plan directly without writing any files or updating Home Assistant entities (`feat: dry run: POST /api/v1/dry-run/<action> solves and returns the plan, writing nothing`). Useful for troubleshooting, reproducing infeasibility, or testing runtime payloads without side effects.
  - `GET /api/v1/plan` & `GET /api/v1/last-run`: Structured JSON inspection of the latest optimization run.
- **Optimization Strategy:**
  - `costfun`: Set to `cost` (minimizes total monetary cost).
  - Feed-in Tariff (`production_price`): `0.082` €/kWh (fixed German EEG feed-in remuneration).
  - Dynamic Import Tariff: Tibber electricity price (`sensor.tibber_electricity_price`).
  - Solcast Solar Forecast: Real-time 48h irradiance forecast passed to EMHASS via `sensor.solcast_pv_forecast_prognose_aktuelle_stunde` and future timesteps.
  - **Dynamic DST Horizon & ML Forecaster Lags (`emhass_basic.yaml`)**:
    - Because EMHASS calculates its optimization horizon in calendar days (`pd.date_range(start, end=start + DateOffset(days=1))`), the 24h window contains `96` steps on normal days, `100` steps (25 hours) on autumn Daylight Saving Time (DST) fall-back transitions, and `92` steps (23 hours) on spring DST transitions.
    - The blueprint dynamically computes `emhass_config_horizon_steps` (matching EMHASS `utils.get_forecast_dates`) and automatically slices or pads `load_cost_forecast` and `p_pv_forecast` (which are generated with up to `100` steps in the input templates) to the exact required length (`92`, `96`, or `100`).
    - For `mlforecaster`, `num_lags` is set to `((1440 * delta_days + 60) / step_minutes) | int` (`100` for 15-minute steps) so `forecast-model-fit` always trains enough lag features to cover a 25-hour fall-back day without throwing `IndexError: list index out of range`.

---

## 2. Blueprint System & JSON Protocol

The system utilizes three core blueprints to decouple scheduling from physical hardware:

```mermaid
flowchart TD
    A[Appliance Trigger / EV Plugged] --> B["input_select.[device]_emhass_status: wait"]
    B --> C["input_text.[device]_emhass_json: needs_optim = true"]
    C --> D["emhass_basic.yaml (Master Controller)"]
    D -->|REST POST /action/dayahead-optim| E[EMHASS Add-on]
    E -->|Optimized Power Schedule| F["sensor.p_deferrable0..N"]
    F -->|Power > 0 on start timestep| G["input_select.[device]_emhass_status: running"]
    G --> H[Physical Device / Wallbox Starts]
    H -->|Cycle Complete / Stop Sensor| I["input_select.[device]_emhass_status: done"]
```

### JSON Helper Payload Schema (`input_text.[device]_emhass_json`)
```json
{
  "po": 11000,    // Nominal power in Watts (W)
  "ho": 2.5,      // Operating hours required (h)
  "st": 0,        // Earliest start timestep index (0 = now)
  "et": 96,       // Latest finish timestep index (96 = 24h at 15m steps)
  "se": false,    // Semi-continuous load (bool)
  "si": true,     // Single constant power block (bool)
  "mp": 4200,     // Minimum power in Watts (W)
  "pe": 2,        // Startup penalty score
  "us": "wait",   // Automation status (done, wait, running, surplus, force)
  "ss": 0         // Actual planned start timestamp (0 = no plan yet)
}
```

---

## 3. go-eCharger Wallbox: PV Surplus vs. EMHASS Grid Scheduling

The go-eCharger controller (`examples/blueprints/emhass_basic_trigger_go_echarger.yaml` / `automation.emhass_deferrable_load_controller_for_go_echarger`) dynamically determines whether to use pure PV surplus charging or EMHASS cost-optimized grid charging:

### Logic Distinction by Season (`goe_pv_surplus_enabled`):
- **Summer (May to September):**
  - When sun is above horizon (`sun.sun == 'above_horizon'`), surplus charging is enabled (`true`).
  - Sets go-eCharger to Mode 4 (eco/surplus), charging dynamically with available solar power.
- **Transition & Winter (October to April):**
  - Surplus charging is enabled **only** if the remaining Solcast daily forecast covers the entire EV charge demand:
    ```jinja2
    {% set is_day = is_state('sun.sun', 'above_horizon') %}
    {% set current_month = now().month %}
    {% if not is_day %}
      {{ false }}
    {% elif current_month in [5, 6, 7, 8, 9] %}
      {{ true }}
    {% else %}
      {% set remaining_pv_kwh = states('sensor.solcast_pv_forecast_prognose_verbleibende_leistung_heute') | float(0.0) %}
      {% set needed_kwh = (states('sensor.emhass_go_echarger_trigger') | float(0.0)) / 1000.0 %}
      {{ needed_kwh > 0 and remaining_pv_kwh >= needed_kwh }}
    {% endif %}
    ```
  - **Deficit Situation (e.g. 40.5 kWh needed vs 14.5 kWh forecast):**
    Surplus mode evaluates to `false`. Status stays `wait`. EMHASS optimizes charging during cheap night hours via `p_deferrable4`.

### Priority, State Machine & Active Charging Control Loop:
- **State Grouping Variables (`force_states`, `surplus_states`, `running_states`)**:
  `emhass_basic_trigger.yaml` defines top-level list variables (`force_states`, `surplus_states`, `running_states`) for state transitions:
  - `force_states`: `['force', 'force-6', 'force-10', 'force-12', 'force-14', 'force-16']`
  - `surplus_states`: `['surplus']`
  - `running_states`: `['running'] + surplus_states + force_states`
- **Strict State Machine Transition Rules (`1320` State Transition Guard)**:
  Both trigger blueprints enforce strict automatic state transitions:
  - **Allowed transitions**: `done -> wait`, `wait -> running`, `running -> force*`, `wait -> surplus`, `surplus -> force*`, `running -> done`, `surplus -> done`, `force* -> done`, `done -> surplus`, and `* -> done`.
  - **Forbidden automatic transitions**: `running -> surplus`, `surplus -> running`, `running -> wait`, `surplus -> wait`. Once an appliance or EV enters `running` or `surplus`, it stays locked in that state until it finishes (`done`) or is upgraded to `force*`.
- **Interruptible vs. Non-Interruptible Loads (`emhass_basic_trigger.yaml`)**:
  - **Non-interruptible (`si: true`, e.g., Dishwasher)**: Stays in `running` with switch `on` until `stop_sensor` drops below threshold (`trigger_strategy: "1"`).
  - **Interruptible (`si: false`, `trigger_strategy: "5"`, e.g., Water Boiler)**: Stays in `running` across multiple EMHASS blocks while `sum(p_deferrable) > 0`, but dynamically pauses the physical switch (`pause_interruptible_switch` -> `value_switch: "off"`) during intermediate 0 W timesteps and turns it back `on` when `p_deferrable > 0`.
- **Active Charging Control Loop (`emhass_basic_trigger.yaml` with `device_type: 'go-e'`)**:
  Runs while the EV is connected and charging (`st in running_states`):
  1. **Full Charge Detection:** When `sensor.emhass_go_echarger_trigger < 10` Wh (target SoC reached), stops charging (`frc = 1`), disables surplus (`fup = off`), sets status and JSON to `done`, and exits the loop.
  2. **Force Mode (`st in force_states`):** Guarantees charging to 100% full at 16A (or selected `force-X` current). Never interrupted by zero EMHASS power.
  3. **EMHASS Basic Mode (Mode 3, `running`):** When `st == 'running'` and `p_deferrable4 > 0`, modulates current ($A = \text{clamp}(\lceil P / 690 \rceil, 6, 16)$) with `frc = 2`, `lmo = 3`, and `fup = off`. If `p_deferrable4 == 0` while `running` (multi-block wait), pauses charging (`frc = 1`) while staying in `running`.
  4. **Surplus Eco Mode (Mode 4, `surplus`):** When `st in surplus_states`, sets Mode 4 at 16A with `fup = on`, and continuously streams `set_pv_data` (grid, pv, battery). If surplus conditions end (`goe_pv_surplus_enabled == false`), pauses (`frc = 1`, `fup = off`) while staying in `surplus`.
  5. **Disconnection Cleanup:** When the EV is unplugged, automatically sets `frc = 1`, `fup = off`, and marks status `done`.

### Key Wallbox Sensors:
- `binary_sensor.goe_297534_car_0`: Car connected to wallbox (`on` / `off`).
- `sensor.vr3ezzkxzpj688123_batterie`: EV battery SoC (%).
- `sensor.emhass_go_echarger_trigger`: Calculated gross energy needed in Wh (95% target SoC, 92.5% charging efficiency).

---

## 4. Battery Storage & SoC Management

### Kostal Plenticore Sensor Quirk: Real PV vs. Total Inverter DC Power
- **Hardware Quirk:** On Kostal Plenticore inverters with a high-voltage battery connected to DC3, `sensor.scb_solar_power` reports total inverter DC power:
  $$\text{Power} = \text{DC1} + \text{DC2} + \text{Battery Discharge (DC3)}$$
- **Critical Rule:** Never use `sensor.scb_solar_power` to determine available solar generation during battery discharge. It causes a runaway positive feedback loop where battery discharge into the car is misidentified as solar surplus.
- **Actual Solar Generation Calculation:**
  ```jinja2
  {{ (states('sensor.scb_dc1_power') | float(0.0)) + (states('sensor.scb_dc2_power') | float(0.0)) }}
  ```
- **Native Kostal Pure PV Sensor (`sensor.scb_sum_power_of_all_pv_dc_inputs`):**
  Kostal also provides `sensor.scb_sum_power_of_all_pv_dc_inputs` (`__virt__pv_P`), which measures pure PV DC power ($\text{DC1} + \text{DC2}$ without DC3 battery discharge/charge). It is preserved in the 60-day recorder retention (`ha_database_purge.yaml`) and configured as `emhass_config_sensor_power_photovoltaics` in `emhass_basic_blueprint.yaml` (EMHASS v0.19.0 gracefully handles partial history across the 60-day lookback window). `emhass_config_set_use_adjusted_pv` remains `false` because Solcast forecasts are already weather- and shading-damped via `solcast-update`.

### Physical Battery Constraints & True 1:1 SoC Mapping
- **Hardware Minimum Floor (10%):** The Kostal BYD/home battery system has a physical hardware floor at 10% to prevent deep discharge degradation. It cannot discharge below 10%.
- **EMHASS Parameter Configuration:**
  - `emhass_config_battery_minimum_state_of_charge` must be set to `0.10` (10%). Never configure it to lower values (such as `0.05`), as that causes the LP solver to schedule unachievable discharges.
  - `emhass_config_inverter_efficiency_dc_ac` and `emhass_config_inverter_efficiency_ac_dc`: Both set to `0.95` (95%) to reflect realistic hybrid inverter conversion losses and prevent unprofitable micro-cycling on small tariff spreads.
  - **Automatic `soc_init` Calculation (`emhass_config_sensor_battery_state_of_charge`):** `emhass_config_soc_init` was removed in `v202612-1`. The blueprint automatically derives `optim.soc_init` 1:1 from `emhass_config_sensor_battery_state_of_charge` (`sensor.scb_battery_soc`) via `(states(sensor) / 100) | round(2)`, clamped to `[battery_minimum_state_of_charge, 1.0]` with fallback to `battery_minimum_state_of_charge` on unavailable/invalid values (preventing LP infeasibility if the physical sensor briefly dips below the 10% floor). Artificial compression or linear shifting (e.g., `(soc - 20) / 80`) or overriding `soc_init` during `Winter Mode Step 1` must NOT be used, as it misrepresents actual available energy to the LP solver.
  - **Consolidated Target SoC (`emhass_config_battery_target_state_of_charge`):** `emhass_config_soc_final` was removed in `v202612-1` and consolidated into `emhass_config_battery_target_state_of_charge` (a multiline `text` selector accepting either a static float `0.0–1.0` or a Jinja2 template, clamped to `[0.0, 1.0]` and rounded to 2 decimals, fallback `0.6`). The computed value feeds both `optim.soc_final` and `save.battery_target_state_of_charge`. In `emhass_basic_blueprint.yaml`, it uses fixed time-window minimums (`night_soc = 0.6` for 20:00–10:00, `first_half_day_soc = 0.7` for 10:00–16:00, `second_half_day_soc = 0.65` for 16:00–20:00) combined with `[current_soc, min_soc] | max`. If the current battery SoC exceeds the window's minimum, EMHASS must restore at least `current_soc` by the end of the 24h horizon, maintaining higher battery reserves during poor PV periods, preventing net battery depletion when EV charging is scheduled overnight, and incentivizing grid charging during cheap tariff windows when solar forecast is insufficient.
  - `emhass_config_weight_battery_discharge`: Set to `0.05` €/kWh (realistic battery degradation cost for the 18 kWh BYD HVS, while reserve protection is handled via `emhass_config_battery_target_state_of_charge` and `emhass_kostal_min_soc_controller.yaml`).
  - **Battery Self-Identification (`set_use_battery_identification` in EMHASS ≥v0.19.0):**
    - Configured via `emhass_config_sensor_power_battery: sensor.scb_battery_power`, `emhass_config_sensor_battery_state_of_charge: sensor.scb_battery_soc` (must remain an `entity` selector so EMHASS receives the exact entity ID), and `emhass_config_battery_identification_trust_tier: suggest` (default `observe`).
    - `set_use_battery_identification` is **not** an input field in `emhass_basic.yaml`; it is automatically calculated as `true` whenever `emhass_config_set_use_battery == true` and both `sensor_power_battery` and `sensor_battery_state_of_charge` are non-empty.
    - Both `sensor.scb_battery_power` and `sensor.scb_battery_soc` are excluded from the 10-day database purge so EMHASS can analyze a full 60-day cycle history.

### Battery Floor & Dynamic Min SoC Control
The Kostal BYD/home battery system operates with a strict hardware floor at 10% to prevent deep discharge degradation.
- The previous **SoC-based 20% recovery hysteresis** was intentionally removed because it caused the inverter to buy 100% of household power from the grid while routing all solar production into battery charging whenever SoC reached $\le 10\%$.
- **Distinction — Stateless `Winter Mode Step 1` Floor Override:** Separate from that removed SoC hysteresis, the controller monitors `sensor.scb_energy_manager_state` (`energy_manager_state_sensor`). Exclusively while the inverter reports `'Winter Mode Step 1'` (stateless, no latch; `'unknown'` during Modbus charging and `'Idle'` do **not** trigger), it enforces a configurable minimum SoC floor (`winter_recovery_soc`, default `25%`, 10–85% in 5% steps) across all states via `min(max(base_target_soc, winter_recovery_soc), max_protect_soc)` without starting active grid charging. Higher EMHASS targets still win.

### Kostal Min SoC Controller Blueprint (`blueprints/automation/emhass_kostal_min_soc_controller.yaml`)
Acts as the **Single Source of Truth** for both `number.scb_battery_min_soc` and `input_select.pv_battery_emhass_status`, coordinating with EMHASS forecasts, household load peaks, and dynamic energy price tiers (`sensor.energy_price_tier`, using a 24h rolling window over `sensor.tibber_rohdaten_cache.price_data`, instantiated via `examples/blueprints/emhass_kostal_min_soc_controller.yaml` / `automation.kostal_min_soc_controller_blueprint`):
- **Triggers**: Time pattern every 5 minutes (`minutes: "/5"`, `seconds: 10`) synchronized after EMHASS optimization runs, immediate state changes of `input_select.pv_battery_emhass_status`, plus `numeric_state` triggers on `sensor.scb_home_power` (`above: load_peak_threshold_w` for `15s` as `load_peak_detected` and `below: load_peak_threshold_w` for `30s` as `load_peak_cleared`).
- **Redundant Write Suppression**: All `number.set_value` (`need_soc_update`) and `input_select.select_option` (`need_status_update`) actions are gated so bus/state updates only occur on actual transitions.
- **Upper Limit Clamp (85% Maximum)**: All target SoC calculations are strictly clamped to a maximum of 85% (`[10, [target, 85] | min] | max`). This preserves a 5% margin below the water boiler stop condition (`stop_value: 90%` in `emhass_basic_trigger_water_boiler.yaml`), preventing the boiler from pulling expensive grid power when solar drops.
- **Start/Stop Hysteresis (`soc_deficit_ok`)**:
  - Starting a new automatic grid charge (`is_emhass_grid_charge` or `is_opportunity_charge`) strictly requires `soc_deficit >= opportunity_min_deficit_soc` (default `10%`).
  - Once charging is active (`input_select.pv_battery_emhass_status in ['running', 'force']`), charging continues smoothly until `soc_deficit < 1.0%` (`current_soc >= target_soc`), preventing premature stops at `soc_deficit = 9%` and avoiding `done <-> running` oscillation.
- **Case 0 (Highest Priority): Force Charging Time Window (`FORCE_WINDOW_CHARGE`)**:
  - Configured in `tariff_config` via `force_window_enabled` (default `false`), `force_window_start`, and `force_window_end` (`datetime` selectors, default `"2026-01-01 00:00:00"`).
  - Evaluates the half-open local interval `[start, end)` via `as_datetime | as_local` (supports overnight ranges; invalid/empty/inverted bounds safely evaluate to `false`).
  - Active when `in_force_window and is_cheap_tariff and current_soc < max_protect_soc`. Overrides the EMHASS plan (and solar abundance), setting `target_soc = max_protect_soc` (`85%`) and `target_battery_status = 'running'` (instead of `'force'`, so the Modbus writer executes identically while the normal state machine cleanly resets `'running'` back to `'done'` when the window ends).
- **Case 1: EMHASS Grid Charging (`GRID_CHARGE`)**:
  - Triggered when `input_select.pv_battery_emhass_status == 'force'` (`is_force_charge`) OR when EMHASS plans true grid-to-battery charging (`is_emhass_grid_charge`: `emhass_grid_to_batt_w = max(0, (-p_batt_fc) - p_pv_fc) >= 500 W`, `p_grid_fc > p_load_fc + 500 W`, `is_cheap_tariff`, `not has_solar_abundance`, and `soc_deficit_ok`). Subtracting `p_pv_fc` ensures running deferrable loads (which inflate `p_grid_forecast` while battery charges purely from PV) never falsely trigger grid charging.
  - Sets `scb_battery_min_soc` to `emhass_grid_charge_soc` (`85%` on `force`, otherwise `ceil(emhass_target_soc / 5) * 5` clamped between 10% and 85%) and sets `input_select.pv_battery_emhass_status` to `'force'` or `'running'`.
- **Case 2: Opportunity Grid Charging upon Forecast Deficit (`OPPORTUNITY_GRID_CHARGE`)**:
  - Triggered during cheap tariff windows (`is_cheap_tariff`) when solar is scarce (`not has_solar_abundance`), remaining Solcast is modest ($\le 8\text{ kWh}$), battery is below ceiling ($< 85\%$), `soc_deficit_ok` holds ($\ge 10\%$ to start, $\ge 1\%$ to continue), and a significant PV deficit ($\ge 500\text{ W}$) or negative battery forecast ($p_{\text{batt}} < -500\text{ W}$) exists.
  - Dynamically raises `number.scb_battery_min_soc` to `opportunity_charge_soc` and sets `input_select.pv_battery_emhass_status` to `'running'`, which immediately dispatches `PV Battery Modbus writer` (register 1034).
- **Case 3: Household Load Peak Protection (`LOAD_PEAK_PROTECT`)**:
  - Decoupled from specific Wallbox entities; monitors total household consumption (`sensor.scb_home_power`, `sensor.scb_home_power_from_grid`, `sensor.emhass_config_home_power_no_var_loads`).
  - When `load_peak_protect_enabled` is `true` and net household power draw (`net_home_load = max(0, home_power - pv_power)`) meets or exceeds `load_peak_threshold_w` (default `3000 W`), locks `scb_battery_min_soc` to `load_peak_protect_soc` and sets `target_battery_status = 'done'`.
  - Uses a 5% ratchet (`base_protect_soc = ceil_current if (current_min_setting >= ceil_current and current_soc > rounded_current) else rounded_current`) so `min_soc` never drops 5% below `current_soc` right after grid charging finishes.
- **Case 4: Economic & Peak Safeguard (`TARIFF_PEAK_PROTECT`)**:
  - Triggered when current tariff is cheap (`is_cheap_tariff`) and solar is scarce (`not has_solar_abundance`).
  - Reserves capacity for upcoming high-tariff periods via `[tariff_protect_soc, emhass_hold_soc if emhass_wants_hold else 10] | max` (with the 5% ratchet on `tariff_protect_soc`) and sets `target_battery_status = 'done'`.
- **Case 5: Solar Abundance & Normal Self-Consumption (`NORMAL_SELF_CONSUMPTION`)**:
  - When solar energy is plentiful (`has_solar_abundance`: `current_soc >= 60%`, `pv_power >= 2500 W`, `solcast_remaining_today >= 12.0 kWh`, or `max_forecast_soc >= 80%`) or during `HIGH_COST` peak hours, `target_soc` is strictly `10%` and `target_battery_status = 'done'`.
  - Ensures `select.battery_charging_usage_mode` is `None` (only written if not already `None`).

### EMHASS PV Battery Modbus Writer (`examples/blueprints/emhass_modbuss_writer_pv_battery.yaml`)
- Acts strictly as the **Modbus Execution Worker** following `input_select.pv_battery_emhass_status` (managed by `Kostal min SoC Controller` or manual `force` selection):
  - **`start_condition`**: `is_cheap_tariff and current_soc < 85 and status_val in ['running', 'force']`.
  - **`stop_condition`**: `current_soc >= 85 or not is_cheap_tariff or status_val not in ['running', 'force']`.
- Eliminates duplicate decision formulas between the two automations and guarantees that `opportunity_min_deficit_soc` (`10%`) and true grid-to-battery power checks in `Kostal min SoC Controller` are never bypassed.
- **Self-Healing Reload Recovery (`emhass_modbus_writer.yaml`)**:
  - `start_condition` accepts `['running', 'force']` (relying on `mode: single` to prevent duplicate loops) so an automation reload or Home Assistant restart while `input_select.pv_battery_emhass_status` is `running` never deadlocks subsequent runs.
  - Retains 20 execution traces (`trace: stored_traces: 20`) so the 5-minute polling trigger does not evict diagnostic traces within 25 minutes.
