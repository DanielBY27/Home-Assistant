---
name: emhass-develop
description: Architectural and development guide for EMHASS energy management in Home Assistant, covering optimization modes, deferrable load scheduling, go-eCharger surplus vs grid charging logic, and a pointer to the battery reference (Kostal min SoC control, Winter Mode, Modbus writer).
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
- **Configuration Ownership:**
  - The EMHASS configuration is maintained only in the EMHASS web UI (or its JSON); `emhass_basic.yaml` never writes it. Reference copy: [`examples/emhass.json`](../../../examples/emhass.json), updated by hand. A direct edit of `/addon_configs/5b918bf2_emhass/config.json` needs an EMHASS restart.
  - Saving in the UI **form view** resets `model_type`, `var_model`, `sklearn_model`, `num_lags`, `split_date_delta`, `perform_backtest`, `data_path` and `deferrable_load_groups` to their defaults (no form field); the JSON view keeps them. Therefore the ML fit parameters stay in the blueprint (`num_lags: 100`, `perform_backtest` on Mondays, extended or overridden by `emhass_config_mlforecaster_payload_overwrite`). For `var_model`, EMHASS falls back to the configured load sensor when it finds its stock value.
  - `optim` must always send `soc_final` (input `emhass_config_battery_target_state_of_charge`, default `"0.35"`, number or template): with `soc_init` but no `soc_final`, EMHASS uses `soc_init` as the final value and does not read `battery_target_state_of_charge`. Change both together.
  - `soc_init` is limited to `[emhass_config_battery_minimum_state_of_charge, 1.0]` (default `0.1`), which must equal `battery_minimum_state_of_charge` in the EMHASS configuration. Neither input is written to that configuration. The variables `emhass_soc_final` and `emhass_soc_min` are calculated from the inputs (limited to `[0.0, 1.0]`, fallback to the default on empty or non-numeric input, `0` is valid).
  - `publish` sends only `number_of_deferrable_loads`, otherwise a new load gets no `sensor.p_deferrableN` until the configuration is changed.
- **Optimization Strategy:**
  - `costfun`: Set to `cost` (minimizes total monetary cost).
  - Feed-in Tariff (`production_price`): `0.082` €/kWh (fixed German EEG feed-in remuneration).
  - Dynamic Import Tariff: Tibber electricity price (`sensor.tibber_electricity_price`).
  - Solcast Solar Forecast: Real-time 48h irradiance forecast passed to EMHASS via `sensor.solcast_pv_forecast_prognose_aktuelle_stunde` and future timesteps. Solcast dampening is neutral (all 24 factors `1.0`); systematic deviations are corrected by EMHASS itself.
    - **Units & alignment (`emhass_config_p_pv_forecast`)**: Solcast `detailedForecast.pv_estimate` is the **mean power in kW** of a 30-min period (not energy). The template converts it with `* 1000` to W only (no further division) and emits two 15-min slots per period. The list starts at the current 15-min slot (`now.minute // 15`); a period that began within the previous 15 min is included once.
    - **Fixed bug (2026-12-15)**: From commit `cb30294` (2025-11-04) until 2026-12-15 an extra `/ 0.5` doubled the PV forecast passed to EMHASS, and `now()` was truncated to 30 min (list shifted by one slot between xx:15-xx:29 and xx:45-xx:59). Old Solcast damp factors were tuned to the doubling and must **not** be re-enabled with the fix. History of `sensor.p_pv_forecast` before 2026-12-15 12:55 is on a different scale (2x, partly corrected by the model since 2026-12-07); the adjusted PV model was force-retrained via a temporary `adjusted_pv_model_max_age: 1`.
  - **`weather_forecast_method: list` (live since 2026-12-11)**: The Solcast-based forecast is passed as the runtime list `pv_power_forecast`, so EMHASS v0.20.0 forces the `list` method anyway (no Open-Meteo PV forecast, `open_meteo_cache_max_age` is irrelevant for PV). Open-Meteo is still fetched for mlforecaster weather features and, with `list`, only to augment weather columns for thermal loads. The method is set in the EMHASS configuration (`list` in `examples/emhass.json`).
  - **Adjusted PV forecast (`set_use_adjusted_pv: true`)**: EMHASS trains a regression model (`adjusted_pv_regression_model`, default `LassoRegression`, retrained every `adjusted_pv_model_max_age` h, set in the EMHASS configuration, default 24) on the history of `sensor.p_pv_forecast` vs. `sensor.scb_sum_power_of_all_pv_dc_inputs`, plus time and solar-elevation features (`adjusted_pv_solar_elevation_threshold`, default 10°). Curtailed steps are excluded when `compute_curtailment: true` (history of `sensor.p_pv_curtailment`). The correction also applies to the runtime-passed `pv_power_forecast` list; on errors EMHASS falls back to the uncorrected forecast. The training window is the global `historic_days_to_retrieve` (60 days). Caveat: the training feature is the already-published (possibly corrected) `sensor.p_pv_forecast`, so watch for over-/under-correction. Rollback: set `set_use_adjusted_pv` back to `false` in the EMHASS configuration.
  - `sensor.pv_forecast_next_24h_emhass` (template helper, [`examples/sensors/pv_forecast_next_24h_emhass.yaml`](../../../examples/sensors/pv_forecast_next_24h_emhass.yaml)): kWh sum of the next 24 h of `sensor.p_pv_forecast`, used by the kiosk dashboard. 
  - `sensor.pv_forecast_remaining_today_emhass` (template helper, [`examples/sensors/pv_forecast_remaining_today_emhass.yaml`](../../../examples/sensors/pv_forecast_remaining_today_emhass.yaml)): kWh sum of the `sensor.p_pv_forecast` steps dated today (from now until midnight). Used by the Kostal min SoC controller (abundance/opportunity thresholds) and the wallbox surplus logic, replacing the former Solcast remaining-today sensor.
  - **Forecast List Length, DST & ML Forecaster Lags (`emhass_basic.yaml`)**:
    - Because EMHASS calculates its optimization horizon in calendar days (`pd.date_range(start, end=start + DateOffset(days=1))`), the 24h window contains `96` steps on normal days, `100` steps (25 hours) on autumn Daylight Saving Time (DST) fall-back transitions, and `92` steps (23 hours) on spring DST transitions.
    - The blueprint does not compute the horizon. EMHASS uses the first entries of a longer list and rejects a shorter one, so lists below `emhass_forecast_min_length` (input `emhass_config_forecast_min_length`, default `300`: 25 h at 5-minute steps, 75 h at 15-minute steps; raise it for smaller steps or longer horizons) are padded (`load_cost_forecast` with the last value, `pv_power_forecast` with `0`); longer lists stay unchanged, a single number becomes a list of that length.
    - For `mlforecaster`, `num_lags` is `100` (15-minute steps; the input overwrite wins) so `forecast-model-fit` always trains enough lag features to cover a 25-hour fall-back day without throwing `IndexError: list index out of range`. Since EMHASS v0.22.0, 30 days of training data or more additionally add daily lags (same time of day on the 7 previous days) to these `num_lags`.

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
  - Surplus charging is enabled **only** if the remaining EMHASS PV forecast for today (`sensor.pv_forecast_remaining_today_emhass`) covers the entire EV charge demand:
    ```jinja2
    {% set is_day = is_state('sun.sun', 'above_horizon') %}
    {% set current_month = now().month %}
    {% if not is_day %}
      {{ false }}
    {% elif current_month in [5, 6, 7, 8, 9] %}
      {{ true }}
    {% else %}
      {% set remaining_pv_kwh = states('sensor.pv_forecast_remaining_today_emhass') | float(0.0) %}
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
  - **Start condition (`wait -> running`, log code `1110`)**: Planned power `p_deferrable > 0`, or `stop_sensor >= stop_value` while the status helper is `wait`. For `switch`/`input_boolean` control entities the stop sensor only counts while the entity is `on` (it can still hold the consumption from before the switch-off). A `go-e` device must also be plugged in.
  - **Plan of a running single constant load**: Applies when both the JSON `us` and the status helper are `running`, `si: true`, a plan is published and the current plan slot is 0 W. The payload then requests only the remaining runtime from now: `st: 0`, `et` = remaining timesteps (configured `ho` minus the time since the status helper last changed, rounded up, at least 1), `ho` = `et` x step length. Without a published plan this rule does not apply.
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

**Detailed reference (read only for battery topics): [`references/battery.md`](./references/battery.md)** — Kostal PV sensor quirk, 10% floor, EMHASS battery parameters, Kostal min SoC controller states (`FORCE_WINDOW_CHARGE`, `GRID_CHARGE`, `OPPORTUNITY_GRID_CHARGE`, `LOAD_PEAK_PROTECT`, `WINTER_RECOVERY_CHARGE`, `FORCE_HOLD`, `TARIFF_PEAK_PROTECT`, `NORMAL_SELF_CONSUMPTION`, `TIER_UNAVAILABLE`), per-tier and per-month inputs, minimum hold time (`min_hold_minutes`), Modbus writer (`modbus_config_min_loops`), and `sensor.scb_energy_manager_state` / `Winter Mode Step 1` knowledge.

Non-negotiable rules (full details in the reference):
- Real PV = `sensor.scb_dc1_power + sensor.scb_dc2_power` (or `sensor.scb_sum_power_of_all_pv_dc_inputs`), never `sensor.scb_solar_power`.
- Battery hardware floor is `10%`; min SoC target is clamped to `[10, 85]`.
- Never raise `number.scb_battery_min_soc` to ≥ SoC without a plan: after 30 min without battery current the inverter switches the battery off (`Winter Mode Step 1`).
