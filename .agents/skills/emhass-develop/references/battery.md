# Battery, Kostal Energy Manager & Min SoC Control

Reference for [`emhass-develop`](../SKILL.md). Read only for battery topics (Kostal Plenticore, BYD storage, min SoC, `Winter Mode Step 1`, grid charging via Modbus).

---

## 1. Battery Storage & SoC Management

### Kostal Plenticore Sensor Quirk: Real PV vs. Total Inverter DC Power
- **Hardware Quirk:** On Kostal Plenticore inverters with a high-voltage battery connected to DC3, `sensor.scb_solar_power` reports total inverter DC power:
  $$\text{Power} = \text{DC1} + \text{DC2} + \text{Battery Discharge (DC3)}$$
- **Critical Rule:** Never use `sensor.scb_solar_power` to determine available solar generation during battery discharge. It causes a runaway positive feedback loop where battery discharge into the car is misidentified as solar surplus.
- **Actual Solar Generation Calculation:**
  ```jinja2
  {{ (states('sensor.scb_dc1_power') | float(0.0)) + (states('sensor.scb_dc2_power') | float(0.0)) }}
  ```
- **Native Kostal Pure PV Sensor (`sensor.scb_sum_power_of_all_pv_dc_inputs`):**
  Kostal also provides `sensor.scb_sum_power_of_all_pv_dc_inputs` (`__virt__pv_P`), which measures pure PV DC power ($\text{DC1} + \text{DC2}$ without DC3 battery discharge/charge). It is preserved in the 60-day recorder retention (`ha_database_purge.yaml`) and configured as `emhass_config_sensor_power_photovoltaics` in `emhass_basic_blueprint.yaml` (EMHASS v0.19.0 gracefully handles partial history across the 60-day lookback window). `emhass_config_set_use_adjusted_pv` is `true` (since 2026-12-07): EMHASS learns shading/soiling corrections itself, and the Solcast dampening factors were reset to neutral (`1.0`) to avoid double dampening. `compute_curtailment` keeps curtailed steps out of the training data.

### Physical Battery Constraints & True 1:1 SoC Mapping
- **Hardware Minimum Floor (10%):** The Kostal BYD/home battery system has a physical hardware floor at 10% to prevent deep discharge degradation. It cannot discharge below 10%.
- **EMHASS Parameter Configuration:**
  - `emhass_config_battery_minimum_state_of_charge` must be set to `0.10` (10%). Never configure it to lower values (such as `0.05`), as that causes the LP solver to schedule unachievable discharges.
  - `emhass_config_inverter_efficiency_dc_ac` and `emhass_config_inverter_efficiency_ac_dc`: Both set to `0.965` (96.5%; input `step` is 0.001) to reflect realistic hybrid inverter conversion losses and prevent unprofitable micro-cycling on small tariff spreads.
  - **Automatic `soc_init` Calculation (`emhass_config_sensor_battery_state_of_charge`):** `emhass_config_soc_init` was removed in `v202612-1`. The blueprint automatically derives `optim.soc_init` 1:1 from `emhass_config_sensor_battery_state_of_charge` (`sensor.scb_battery_soc`) via `(states(sensor) / 100) | round(2)`, clamped to `[battery_minimum_state_of_charge, 1.0]` with fallback to `battery_minimum_state_of_charge` on unavailable/invalid values (preventing LP infeasibility if the physical sensor briefly dips below the 10% floor). Artificial compression or linear shifting (e.g., `(soc - 20) / 80`) or overriding `soc_init` during `Winter Mode Step 1` must NOT be used, as it misrepresents actual available energy to the LP solver.
  - **Consolidated Target SoC (`emhass_config_battery_target_state_of_charge`):** `emhass_config_soc_final` was removed in `v202612-1` and consolidated into `emhass_config_battery_target_state_of_charge` (a multiline `text` selector accepting either a static float `0.0–1.0` or a Jinja2 template, clamped to `[0.0, 1.0]` and rounded to 2 decimals, fallback `0.6`). The computed value feeds both `optim.soc_final` and `save.battery_target_state_of_charge`. In `emhass_basic_blueprint.yaml` (winter-profile experiment, local change), it uses a fixed seasonal target independent of the current SoC: `0.35` for October–March (`current_month = now().month`) and `0.3` otherwise. The former `[current_soc, min_soc] | max` coupling (night 0.6, 0.7, 0.65) forced EMHASS to hold or re-buy every discharged kWh within 24 h (dry-run: no planned net discharge when `soc_final >= soc_init`); the old logic existed only to force grid charging. Rollback: restore the time-window template from git history.
  - `emhass_config_weight_battery_discharge`: Set to `0.02` €/kWh (realistic battery degradation cost for the BYD Battery-Box Premium HVS storage (2 towers x 4 modules x 2.56 kWh = 20.48 kWh usable per type plate), while reserve protection is handled via `emhass_config_battery_target_state_of_charge` and `emhass_kostal_min_soc_controller.yaml`).
  - `emhass_config_battery_charge_efficiency` and `emhass_config_battery_discharge_efficiency`: Both set to `0.944` in the example instance (identified battery round-trip ~0.886). Keep in sync with the efficiency constants of `sensor.energy_price_tier` ([examples/custom_template_energy_price_tier.yaml](../../../examples/custom_template_energy_price_tier.yaml)).
  - **Battery Self-Identification (`set_use_battery_identification` in EMHASS ≥v0.19.0):**
    - Configured via `emhass_config_sensor_power_battery: sensor.scb_battery_power`, `emhass_config_sensor_battery_state_of_charge: sensor.scb_battery_soc` (must remain an `entity` selector so EMHASS receives the exact entity ID), and `emhass_config_battery_identification_trust_tier: suggest` (default `observe`).
    - `set_use_battery_identification` is **not** an input field in `emhass_basic.yaml`; it is automatically calculated as `true` whenever `emhass_config_set_use_battery == true` and both `sensor_power_battery` and `sensor_battery_state_of_charge` are non-empty.
    - Both `sensor.scb_battery_power` and `sensor.scb_battery_soc` are excluded from the 10-day database purge so EMHASS can analyze a full 60-day cycle history.

### Battery Floor & Dynamic Min SoC Control
The Kostal BYD/home battery system operates with a strict hardware floor at 10% to prevent deep discharge degradation.
- The previous **SoC-based 20% recovery hysteresis** and the **passive `Winter Mode Step 1` floor override** were removed because raising `min_soc` above `current_soc` without active charging keeps the battery DC bus locked (`0 V`) in `Winter Mode Step 1`.
- **Active `Winter Mode Step 1` Recovery Charging (`WINTER_RECOVERY_CHARGE`):** Instead of a passive floor, the controller monitors `sensor.scb_energy_manager_state` (`energy_manager_state_sensor`) and actively wakes the battery via grid charging during allowed price tiers (`LOW_COST`, `MODERATE`), using `winter_recovery_soc` (default `25%`, 10–85% in 5% steps) as the recovery target SoC (Cases A–D below).

### Kostal Min SoC Controller Blueprint (`blueprints/automation/emhass_kostal_min_soc_controller.yaml`)
Acts as the **Single Source of Truth** for both `number.scb_battery_min_soc` and `input_select.pv_battery_emhass_status`, coordinating with EMHASS forecasts, household load peaks, and dynamic energy price tiers (`sensor.energy_price_tier`, custom YAML template sensor in [examples/custom_template_energy_price_tier.yaml](../../../examples/custom_template_energy_price_tier.yaml): `LOW_COST` below 0.30 EUR/kWh, else `HIGH_COST` above the discharge break-even price (`min_forecast_price / eta_total + weight_battery_discharge`, eta_total 0.944² x 0.965²), else `MODERATE`; instantiated via `examples/blueprints/emhass_kostal_min_soc_controller.yaml` / `automation.kostal_min_soc_controller_blueprint`):
- **Triggers**: Time pattern every 5 minutes (`minutes: "/5"`, `seconds: 10`) synchronized after EMHASS optimization runs, immediate state changes of `input_select.pv_battery_emhass_status`, plus `numeric_state` triggers on `sensor.scb_home_power` (`above: load_peak_threshold_w` for `15s` as `load_peak_detected` and `below: load_peak_threshold_w` for `30s` as `load_peak_cleared`).
- **Redundant Write Suppression**: All `number.set_value` (`need_soc_update`) and `input_select.select_option` (`need_status_update`) actions are gated so bus/state updates only occur on actual transitions.
- **Upper Limit Clamp (85% Maximum)**: All target SoC calculations are strictly clamped to a maximum of 85% (`[10, [target, 85] | min] | max`). This preserves a 5% margin below the water boiler stop condition (`stop_value: 90%` in `emhass_basic_trigger_water_boiler.yaml`), preventing the boiler from pulling expensive grid power when solar drops.
- **Start/Stop Hysteresis (`soc_deficit_ok`)**:
  - Starting a new automatic grid charge (`is_emhass_grid_charge` or `is_opportunity_charge`) strictly requires `soc_deficit >= opportunity_min_deficit_soc` (blueprint default `10%`; deployed instance in `examples/blueprints/emhass_kostal_min_soc_controller.yaml` uses `5%`).
  - Once charging is active (`input_select.pv_battery_emhass_status in ['running', 'force']`), charging continues smoothly until `soc_deficit < 1.0%` (`current_soc >= target_soc`), preventing premature stops at `soc_deficit = 9%` and avoiding `done <-> running` oscillation.
- **Case 0 (Highest Priority): Force Charging Time Window (`FORCE_WINDOW_CHARGE`)**:
  - Configured in `tariff_config` via `force_window_enabled` (default `false`), `force_window_start`, and `force_window_end` (`datetime` selectors, default `"2026-01-01 00:00:00"`).
  - Evaluates the half-open local interval `[start, end)` via `as_datetime | as_local` (supports overnight ranges; invalid/empty/inverted bounds safely evaluate to `false`).
  - Active when `in_force_window and is_cheap_tariff and current_soc < max_protect_soc`. Overrides the EMHASS plan (and solar abundance), setting `target_soc = max_protect_soc` (`85%`) and `target_battery_status = 'running'` (instead of `'force'`, so the Modbus writer executes identically while the normal state machine cleanly resets `'running'` back to `'done'` when the window ends).
- **Case 1: EMHASS Grid Charging (`GRID_CHARGE`)**:
  - Triggered when `input_select.pv_battery_emhass_status == 'force'` (`is_force_charge`) OR when EMHASS plans true grid-to-battery charging (`is_emhass_grid_charge`: `emhass_grid_to_batt_w = max(0, (-p_batt_fc) - p_pv_fc) >= 500 W`, `p_grid_fc > p_load_fc + 500 W`, `is_cheap_tariff`, `not has_solar_abundance`, and `soc_deficit_ok`). Subtracting `p_pv_fc` ensures running deferrable loads (which inflate `p_grid_forecast` while battery charges purely from PV) never falsely trigger grid charging.
  - Sets `scb_battery_min_soc` to `emhass_grid_charge_soc` (`85%` on `force`, otherwise `ceil(emhass_target_soc / 5) * 5` clamped between 10% and 85%) and sets `input_select.pv_battery_emhass_status` to `'force'` or `'running'`.
- **Case 2: Opportunity Grid Charging upon Forecast Deficit (`OPPORTUNITY_GRID_CHARGE`)**:
  - Triggered during cheap tariff windows (`is_cheap_tariff`) when solar is scarce (`not has_solar_abundance`), remaining EMHASS PV forecast today is modest and valid (`pv_forecast_valid`) ($\le 8\text{ kWh}$), battery is below ceiling ($< 85\%$), `soc_deficit_ok` holds ($\ge 10\%$ to start, $\ge 1\%$ to continue), and a significant PV deficit ($\ge 500\text{ W}$) or negative battery forecast ($p_{\text{batt}} < -500\text{ W}$) exists.
  - Dynamically raises `number.scb_battery_min_soc` to `opportunity_charge_soc` and sets `input_select.pv_battery_emhass_status` to `'running'`, which immediately dispatches `PV Battery Modbus writer` (register 1034).
- **Case 3: Household Load Peak Protection (`LOAD_PEAK_PROTECT`)**:
  - Decoupled from specific Wallbox entities; monitors total household consumption (`sensor.scb_home_power`, `sensor.scb_home_power_from_grid`, `sensor.emhass_config_home_power_no_var_loads`).
  - When `load_peak_protect_enabled` is `true` and net household power draw (`net_home_load = max(0, home_power - pv_power)`) meets or exceeds `load_peak_threshold_w` (default `3000 W`), locks `scb_battery_min_soc` to `load_peak_protect_soc` and sets `target_battery_status = 'done'` (`Winter Mode Step 1` is deliberately accepted while heavy loads such as EV charging run).
  - Uses a 5% ratchet (`base_protect_soc = ceil_current if (current_min_setting >= ceil_current and current_soc > rounded_current) else rounded_current`) so `min_soc` never drops 5% below `current_soc` right after grid charging finishes.
- **Case 4: Winter Mode Recovery Charging (`WINTER_RECOVERY_CHARGE`)**:
  - Evaluated when `energy_manager_state == 'Winter Mode Step 1'` (entry) or while an active recovery charge continues (`is_already_charging` and `pv_power < abundance_min_pv`), logged via `context.winter_recovery_charge` (`'A'`, `'B'`, `'D'`, or `'none'`):
    - **Case A (`current_soc < winter_recovery_soc` and `is_cheap_tariff`)**: Sets `target_soc = winter_recovery_soc` (default `25%`) and `target_battery_status = 'running'`. Continues across `unknown`/`Idle` transitions until `current_soc >= winter_recovery_soc`.
    - **Case B (`winter_recovery_soc <= current_soc < max_protect_soc`, `is_emhass_valid`, `soc_deficit >= 1.0`, and `is_cheap_tariff`)**: Sets `target_soc = ceil(emhass_target_soc / 5) * 5` (capped at `max_protect_soc`) and `target_battery_status = 'running'`. Continues until `soc_deficit < 1.0`. Skipped if EMHASS forecast is unavailable.
    - **Former Case C (removed in `v202612-5`)**: The 5% min-SoC dip (`rounded_current - 5`, status `running`, 3-loop wake-up pulse) never reliably ended `Winter Mode Step 1` (observed 12.-14.12.2026: 7 entries in one night despite the dip). With Step 1 active, a cheap tier and neither Case A nor B applicable, the controller now falls through to `TARIFF_PEAK_PROTECT` (min SoC = `emhass_protect_soc`, status `done`, `winter_recovery_charge = 'none'`).
    - **Case D (`Winter Mode Step 1` and `not is_cheap_tariff` / `HIGH_COST`)**: No grid charging and no passive floor lift; falls through to the base state machine (`NORMAL_SELF_CONSUMPTION`, `target_soc = 10%`, `target_battery_status = 'done'`) and logs `winter_recovery_charge = 'D'`.
- **Case 5: Economic & Peak Safeguard (`TARIFF_PEAK_PROTECT`)**:
  - Triggered when current tariff is cheap (`is_cheap_tariff`) and solar is scarce (`not has_solar_abundance`).
  - Aligns `min_soc` with the EMHASS plan via `emhass_protect_soc = min(ceil5(emhass_target_soc), base_protect_soc)`, clamped to `[hardware_floor_soc, max_protect_soc]`, and sets `target_battery_status = 'done'`. The lower of the EMHASS value and the (rounded) current SoC wins, so `min_soc` never exceeds the current SoC and drops to the EMHASS level when that is lower (e.g. SoC 46 %, EMHASS 37 % -> `40`, not `45`).
  - `ceil5` rounds **up** (37 % -> 40 %). The 5% ratchet stays inside `base_protect_soc`, so `min_soc` does not fall below it right after grid charging unless the EMHASS value is lower.
  - Independent of `emhass_wants_hold`: the EMHASS value is used even when EMHASS plans discharge (`p_batt_forecast > 50 W`). If the EMHASS forecast is invalid (`is_emhass_valid = false`), falls back to `tariff_protect_soc` (current-SoC-based, conservative). `emhass_hold_power_threshold` is kept for compatibility/trace output only.
  - No Winter dip anymore (former Case C removed in `v202612-5`): during `Winter Mode Step 1` without Case A/B the min SoC simply stays at `emhass_protect_soc`, so there is no 5% pendulum (e.g. 60/55/60) and no extra Modbus writes.
  - `LOAD_PEAK_PROTECT` (Case 3) is unchanged and keeps `load_peak_protect_soc = base_protect_soc`.
- **Case 6: Solar Abundance & Normal Self-Consumption (`NORMAL_SELF_CONSUMPTION`)**:
  - When solar energy is plentiful (`has_solar_abundance`: `pv_power >= 2500 W`, `pv_forecast_remaining >= 12.0 kWh`, or `max_forecast_soc >= 80%`; the battery SoC alone is deliberately NOT a criterion, otherwise discharge would be released at high SoC and grid re-charging would start right below the threshold) or during `HIGH_COST` peak hours, `target_soc` is strictly `10%` and `target_battery_status = 'done'`.
  - Ensures `select.battery_charging_usage_mode` is `None` (only written if not already `None`).

### EMHASS PV Battery Modbus Writer (`examples/blueprints/emhass_modbuss_writer_pv_battery.yaml`)
- Acts strictly as the **Modbus Execution Worker** following `input_select.pv_battery_emhass_status` (managed by `Kostal min SoC Controller` or manual `force` selection):
  - **`start_condition`**: `is_cheap_tariff and current_soc <= 85 and status_val in ['running', 'force']` (`<= 85` allows short 3-loop winter recovery wake-up charges when SoC is at `85%`).
  - **`stop_condition`**: `current_soc >= 85 or not is_cheap_tariff or status_val not in ['running', 'force']`.
  - **`modbus_config_min_loops`**: Configured to `3` (`0` = disabled by default in `emhass_modbus_writer.yaml`). The `while` loop continues while `(not stop_condition or repeat.index <= min_loops) and price_allowed`, guaranteeing 3 write iterations (~75 s) for winter recovery pulses (Cases A/B) while keeping disallowed price tiers (`HIGH_COST`) as a hard immediate abort.
- Eliminates duplicate decision formulas between the two automations and guarantees that `opportunity_min_deficit_soc` (`10%`) and true grid-to-battery power checks in `Kostal min SoC Controller` are never bypassed.
- **Self-Healing Reload Recovery (`emhass_modbus_writer.yaml`)**:
  - `start_condition` accepts `['running', 'force']` (relying on `mode: single` to prevent duplicate loops) so an automation reload or Home Assistant restart while `input_select.pv_battery_emhass_status` is `running` never deadlocks subsequent runs.
  - Retains 20 execution traces (`trace: stored_traces: 20`) so the 5-minute polling trigger does not evict diagnostic traces within 25 minutes.

---

## 2. Kostal Energy Manager State (`sensor.scb_energy_manager_state`)

### Hardware & Modbus facts
- Inverter: PLENTICORE plus 10 (art. no. 10335959), UI 01.30.12092. Modbus/SunSpec TCP port `1502`, unit ID `71`, byte order selectable (little-endian CDAB = Kostal default, big-endian ABCD = SunSpec).
- Smart meter: KOSTAL Smart Energy Meter G2 (KSEM, SW 2.7.2). Modbus-TCP slave is **disabled**; it feeds grid power to the inverter (seen as `sensor.scb_grid_power`).
- Manufacturer Modbus spec: register `104` = "State of energy manager" (U16, read-only), register `1038` = Minimum SOC (read/write, written by our controller), register `1034` = battery charge/discharge power setpoint (negative = charge). The spec does **not** explain when a state is entered.
- Sign of `sensor.scb_battery_power`: positive = discharge, negative = charge.

### Raw value mapping
| Raw `EM_State` | HA text |
|---|---|
| 0 | `Idle` |
| 1, 4 | n/a (exist, unnamed) |
| 2 | `Emergency Battery Charge` (never observed) |
| 8 | `Winter Mode Step 1` |
| 16 | `Winter Mode Step 2` (never observed) |
| 256 (0x100) | not mapped → HA shows `unknown`; **= battery grid charging** (confirmed by inverter log) |

- `unavailable` = short (5-10 s) connection drop of the integration, together with `number.scb_battery_min_soc` and `switch.scb_battery_strategy`. Not an inverter state.
- `number.scb_battery_min_home_consumption` stayed at `50` and `switch.scb_battery_strategy` stayed `on`.

### `Winter Mode Step 1` = battery physically switched off (confirmed)
- Battery DC3 voltage falls from ~418 V to 0 V within 5-10 min; battery power is 0 W; grid covers the whole base load (~250-500 W). On exit the voltage returns to 320-420 V within ≤ 5 min. Battery temperature is identical in all states (no cold-shutdown link).
- **Two-step trigger created by our own hold logic** (min SoC ≥ SoC):
  1. Min SoC ≥ SoC locks discharge → current 0 W, state still `Idle`.
  2. **30 min after the last non-zero battery current** (charging or discharging) the inverter switches the battery off → `Winter Mode Step 1`. HA-measured delay: 30:03-30:10 min (8 of 8 cases, poll delay 3-10 s); log: 14 of 14 cases 30-35 min. Also applies after the end of a grid charge.
- **Exit:** (a) min SoC lowered below SoC → `Idle` within ~4-11 s (once 44 s); (b) PV yield starts: on 05.12.2026 exit at ~149 W PV (127 W and ~133 W were not enough) while min SoC (25 %) was still above SoC (23 %) — single data point, threshold ~135-149 W.
- At the hardware floor (SoC 10 %, min SoC 10 %) min SoC cannot be lowered further → only charging leaves the state.
- SoC value keeps drifting down in the lock (0-0.64 %/h, BMS-side) although battery power reads 0 W; SoC fell to 4-8 % without `Winter Mode Step 2` or emergency charge.
- Night EV charging (3-9 kW) often coincides with the lock; the hold deliberately prevents battery discharge into the car (`LOAD_PEAK_PROTECT`), so this is not a loss.
- Cost estimate 25.11.-05.12.2026: ~69 of 250 h locked (PV < 60 W), ~52 kWh grid import (~15 EUR), partly intended hold during EV charging.
- Very small currents (4-15 W, charging) **with PV present** kept the battery connected 35-55 min without lock (29.11.2026). Untested whether the small current or PV prevents the shutdown.

### Open questions (not verified)
- Is `Winter Mode Step 1` Kostal-internal logic or only the label for the min-SoC lock (installer menu in the Kostal UI must be checked manually by the user)?
- When does `Winter Mode Step 2` occur (SoC, min SoC)? Real standby loss of the battery? Does a small hold current (e.g. 20-50 W) prevent the 30-min shutdown (untested)? Cause of min-SoC flutter (29.11.2026 10:25-12:00 and 02.12.2026 17:52-18:04, min SoC 10-55 every few minutes)?
- Effect of `WINTER_RECOVERY_CHARGE`: recurrence cycle (R1: hold → 30 min idle → lock → short charge, former Case C, removed in v202612-5), proof that a short charge ends the lock (R2), cost of Case A (up to ~1-1.5 kWh).

### Key sensors
| Sensor | Purpose |
|---|---|
| `sensor.scb_energy_manager_state` | target state |
| `number.scb_battery_min_soc` | control value written by our controller |
| `sensor.scb_battery_soc` / `sensor.scb_battery_power` | SoC / power (+ discharge, − charge) |
| `sensor.scb_sum_power_of_all_pv_dc_inputs` (or `scb_dc1_power` + `scb_dc2_power`) | real PV (never `scb_solar_power`) |
| `sensor.scb_grid_power`, `sensor.scb_home_power_from_grid` | grid import |
| `sensor.scb_home_power`, `sensor.scb_home_power_from_battery` | house load / battery share |
| `sensor.scb_pv_to_battery_power` | PV charging of the battery |
| `sensor.scb_battery_charge_from_grid_day`, `..._from_pv_day`, `sensor.scb_home_consumption_from_battery_day` | daily energy by source |
| `sensor.scb_battery_cycles` | cycle counter (579 on 05.12.2026) |
| `sensor.scb_inverter_state` | inverter operating state |

### Optimization ideas (not decided)
Hold with a 2-3 % margin below SoC instead of hold = SoC; hold only if the EMHASS plan discharges in the lock period (`sensor.p_batt_forecast`); hysteresis/minimum hold duration for min-SoC changes; never set hold targets below 10 %.
