import pytest
import json
import yaml
from ha_mock import load_example_inputs, load_blueprint_and_render_variables, HomeAssistantMockEnv

def setup_basic_mock(overrides=None, trigger=None):
    """
    Helper function to load the base emhass_basic configuration
    and apply specific state / trigger overrides for concise testing.
    """
    with open('tests/mocks/emhass_basic_mock.json', 'r') as f:
        mock_data = json.load(f)

    # Apply base emhass_basic example overrides First
    example_inputs = load_example_inputs('examples/blueprints/emhass_basic_blueprint.yaml')
    mock_data["inputs"].update(example_inputs)
    
    # Apply specific state overrides
    if overrides:
        for entity_id, state_val in overrides.items():
            if entity_id not in mock_data["states"] or not isinstance(mock_data["states"][entity_id], dict):
                prev_state = mock_data["states"].get(entity_id, "unknown")
                mock_data["states"][entity_id] = {"state": str(prev_state), "attributes": {}}
                
            if isinstance(state_val, dict):
                if "state" in state_val:
                    mock_data["states"][entity_id]["state"] = state_val["state"]
                if "attributes" in state_val:
                    mock_data["states"][entity_id]["attributes"].update(state_val["attributes"])
            else:
                mock_data["states"][entity_id]["state"] = str(state_val)

    if trigger:
        mock_data["trigger"] = trigger

    return mock_data

@pytest.mark.parametrize("scenario, overrides, trigger, check_type", [
    ("publish_config", None, None, "publish"),
    ("optim_structure", None, None, "optim_base"),
    ("emhass_v017_reset_done", None, None, "done_reset"),
])
def test_emhass_basic_scenarios(scenario, overrides, trigger, check_type):
    """
    Consolidated test function for various emhass_basic scenarios using parametrization.
    """
    mock_data = setup_basic_mock(overrides, trigger)
    variables = load_blueprint_and_render_variables('blueprints/automation/emhass_basic.yaml', mock_data)
    
    assert "context" in variables, f"Context missing in rendered variables for scenario: {scenario}"
    context_raw = variables["context"]
    context_json = json.loads(context_raw) if isinstance(context_raw, str) else context_raw
    
    if check_type == "publish":
        # Validates that the publish payload is correctly constructed
        publish_payload = context_json["result"]["publish"]
        assert publish_payload["force_update_data"] == True
        assert publish_payload["get_data_from_home_assistant"] == True

    elif check_type == "optim_base":
        # Validates the basic structure of the optim payload
        optim_payload = context_json["result"]["optim"]
        assert optim_payload["number_of_deferrable_loads"] == 5
        assert len(optim_payload["nominal_power_of_deferrable_loads"]) == 5
        # Dishwasher (0) and Wallbox (4) are 'done' in mock defaults.
        # Previously they were reset to 0, but now they retain their nominal power.
        assert optim_payload["nominal_power_of_deferrable_loads"][0] == 2500
        assert optim_payload["nominal_power_of_deferrable_loads"][4] == 11000

    elif check_type == "done_reset":
        # Verifies that for 'done' status loads, all technical parameters are reset to 0 (EMHASS v0.17)
        optim_payload = context_json["result"]["optim"]
        
        # Index 0 is Dishwasher (status: 'done' in emhass_basic_mock.json)
        idx = 0
        assert optim_payload["operating_hours_of_each_deferrable_load"][idx] == 0
        assert optim_payload["start_timesteps_of_each_deferrable_load"][idx] == 0
        # assert optim_payload["end_timesteps_of_each_deferrable_load"][idx] == 0 # User intentional change: et is no longer reset to 0
        assert optim_payload["nominal_power_of_deferrable_loads"][idx] == 2500
        assert optim_payload["minimum_power_of_deferrable_loads"][idx] == 0
        assert optim_payload["set_deferrable_startup_penalty"][idx] == 0
        
        # Index 1 is Tumble Dryer (status: 'wait') - should NOT be 0
        idx_wait = 1
        assert optim_payload["nominal_power_of_deferrable_loads"][idx_wait] > 0


@pytest.mark.parametrize("status_code, notify_enabled, expected_notification", [
    (200, True, False),   # EMHASS v0.17.7+ success returns 200 -> no failure notification
    (201, True, False),   # Legacy EMHASS v0.17.6 success returns 201 -> no failure notification
    (400, True, True),    # Bad request / failure -> notification triggered
    (500, True, True),    # Internal server error -> notification triggered
    (200, False, False),  # Notifications disabled -> no notification
    (400, False, False),  # Notifications disabled -> no notification
])
def test_emhass_basic_notification_status_codes(status_code, notify_enabled, expected_notification):
    """
    Verifies that the blueprint notification condition does not trigger on HTTP 200 or 201,
    but does trigger on HTTP errors (400, 500) when notify_enabled is True.
    """
    mock_data = setup_basic_mock()
    env = HomeAssistantMockEnv(mock_data)
    
    context_str = json.dumps({
        "automation": {
            "notify_enabled": notify_enabled,
            "notify_group": "persistent_notification"
        }
    })
    
    template_str = "{{ (context | from_json).automation.notify_enabled | bool and response.status not in [200, 201] }}"
    template = env.env.from_string(template_str)
    result = template.render(context=context_str, response={"status": status_code})
    
    assert (result.strip().lower() == "true") == expected_notification


SOC_FINAL_TIME_WINDOW_TEMPLATE = (
    "{%- set current_hour = now().hour -%}"
    "{%- set current_soc = (states('sensor.scb_battery_soc') | float(10) / 100) | round(2) -%}"
    "{%- set night_soc = 0.6 -%}"
    "{%- set first_half_day_soc = 0.7 -%}"
    "{%- set second_half_day_soc = 0.65 -%}"
    "{%- if current_hour >= 10 and current_hour < 16 -%}"
    "{%- set min_soc = first_half_day_soc -%}"
    "{%- elif current_hour >= 16 and current_hour < 20 -%}"
    "{%- set min_soc = second_half_day_soc -%}"
    "{%- else -%}"
    "{%- set min_soc = night_soc -%}"
    "{%- endif -%}"
    "{{ [current_soc, min_soc] | max }}"
)


@pytest.mark.parametrize("now_iso, battery_soc, expected_soc_final", [
    ("2026-10-23T22:00:00+02:00", "20", 0.6),   # Night (20-10h), current < min (0.20 < 0.60) -> 0.60
    ("2026-10-23T08:00:00+02:00", "75", 0.75),  # Night/Morning (20-10h), current > min (0.75 > 0.60) -> 0.75
    ("2026-10-23T12:00:00+02:00", "35", 0.7),   # First half day (10-16h), current < min (0.35 < 0.70) -> 0.70
    ("2026-10-23T14:00:00+02:00", "85", 0.85),  # First half day (10-16h), current > min (0.85 > 0.70) -> 0.85
    ("2026-10-23T18:00:00+02:00", "25", 0.65),  # Second half day (16-20h), current < min (0.25 < 0.65) -> 0.65
    ("2026-10-23T19:00:00+02:00", "70", 0.7),   # Second half day (16-20h), current > min (0.70 > 0.65) -> 0.70
])
def test_emhass_basic_soc_final_calculation(now_iso, battery_soc, expected_soc_final):
    """
    Verifies that emhass_config_battery_target_state_of_charge evaluates the time-based
    minimum SoC template (20-10h: 0.6, 10-16h: 0.7, 16-20h: 0.65), preserves current_soc
    if higher, and populates both optim['soc_final'] and save['battery_target_state_of_charge'].
    """
    mock_data = setup_basic_mock(overrides={"sensor.scb_battery_soc": battery_soc})
    mock_data["now"] = now_iso
    mock_data["inputs"].pop("emhass_config_soc_final", None)
    mock_data["inputs"]["emhass_config_battery_target_state_of_charge"] = SOC_FINAL_TIME_WINDOW_TEMPLATE

    variables = load_blueprint_and_render_variables('blueprints/automation/emhass_basic.yaml', mock_data)
    context_raw = variables["context"]
    context_json = json.loads(context_raw) if isinstance(context_raw, str) else context_raw
    optim_payload = context_json["result"]["optim"]
    save_payload = context_json["result"]["save"]

    assert float(optim_payload["soc_final"]) == pytest.approx(expected_soc_final, 0.001)
    assert float(save_payload["battery_target_state_of_charge"]) == pytest.approx(expected_soc_final, 0.001)


@pytest.mark.parametrize("target_input, expected_soc_final", [
    (0.6, 0.6),          # Static float
    ("0.6", 0.6),        # Static string
    ("0.726", 0.73),     # Rounded to 2 decimal places
    ("", 0.6),           # Empty string -> fallback 0.6
    (None, 0.6),         # None -> fallback 0.6
    ("invalid", 0.6),    # Invalid string -> fallback 0.6
    ("1.25", 1.0),       # Above upper bound -> clamped to 1.0
    ("-0.2", 0.0),       # Below lower bound -> clamped to 0.0
])
def test_emhass_basic_soc_final_static_fallback_and_clamping(target_input, expected_soc_final):
    """
    Verifies static numeric/string values, invalid/empty fallbacks (0.6), and [0.0, 1.0] clamping
    for emhass_config_battery_target_state_of_charge in both optim and save payloads.
    """
    mock_data = setup_basic_mock()
    mock_data["inputs"].pop("emhass_config_soc_final", None)
    mock_data["inputs"]["emhass_config_battery_target_state_of_charge"] = target_input

    variables = load_blueprint_and_render_variables('blueprints/automation/emhass_basic.yaml', mock_data)
    context_raw = variables["context"]
    context_json = json.loads(context_raw) if isinstance(context_raw, str) else context_raw
    optim_payload = context_json["result"]["optim"]
    save_payload = context_json["result"]["save"]

    assert float(optim_payload["soc_final"]) == pytest.approx(expected_soc_final, 0.001)
    assert float(save_payload["battery_target_state_of_charge"]) == pytest.approx(expected_soc_final, 0.001)


@pytest.mark.parametrize(
    "battery_soc_state, soc_sensor_input, min_soc, expected_soc_init, expected_save_sensor, expected_batt_ident",
    [
        # Normal SoC values (1:1 mapping, rounded to 2 decimal places)
        ("43", "sensor.scb_battery_soc", 0.1, 0.43, "sensor.scb_battery_soc", True),
        ("75.4", "sensor.scb_battery_soc", 0.1, 0.75, "sensor.scb_battery_soc", True),
        # Below battery_minimum_state_of_charge -> clamped to min_soc (prevents LP infeasibility)
        ("9", "sensor.scb_battery_soc", 0.1, 0.1, "sensor.scb_battery_soc", True),
        # Boundary clamping
        ("105", "sensor.scb_battery_soc", 0.1, 1.0, "sensor.scb_battery_soc", True),
        ("-5", "sensor.scb_battery_soc", 0.1, 0.1, "sensor.scb_battery_soc", True),
        # Unknown / unavailable sensor state -> fallback to battery_minimum_state_of_charge
        ("unknown", "sensor.scb_battery_soc", 0.1, 0.1, "sensor.scb_battery_soc", True),
        ("unavailable", "sensor.scb_battery_soc", 0.1, 0.1, "sensor.scb_battery_soc", True),
        # Empty / None sensor input -> fallback to battery_minimum_state_of_charge
        ("50", "", 0.1, 0.1, "sensor.battery_state_of_charge", False),
        ("50", None, 0.1, 0.1, "sensor.battery_state_of_charge", False),
    ],
)
def test_emhass_basic_soc_init_auto_calculation(
    battery_soc_state,
    soc_sensor_input,
    min_soc,
    expected_soc_init,
    expected_save_sensor,
    expected_batt_ident,
):
    """
    Verifies that soc_init is automatically derived 1:1 from emhass_config_sensor_battery_state_of_charge,
    clamped to [battery_minimum_state_of_charge, 1.0] with fallback to battery_minimum_state_of_charge,
    while preserving sensor_battery_state_of_charge and set_use_battery_identification in save payload.
    """
    mock_data = setup_basic_mock(overrides={"sensor.scb_battery_soc": battery_soc_state})
    mock_data["inputs"].pop("emhass_config_soc_init", None)
    mock_data["inputs"]["emhass_config_sensor_battery_state_of_charge"] = soc_sensor_input
    mock_data["inputs"]["emhass_config_battery_minimum_state_of_charge"] = min_soc

    variables = load_blueprint_and_render_variables('blueprints/automation/emhass_basic.yaml', mock_data)
    context_raw = variables["context"]
    context_json = json.loads(context_raw) if isinstance(context_raw, str) else context_raw
    optim_payload = context_json["result"]["optim"]
    save_payload = context_json["result"]["save"]

    assert float(optim_payload["soc_init"]) == pytest.approx(expected_soc_init, 0.001)
    assert save_payload["sensor_battery_state_of_charge"] == expected_save_sensor
    assert save_payload["set_use_battery_identification"] is expected_batt_ident


def test_emhass_basic_removed_soc_overwrite_inputs():
    """
    Verifies that legacy overwrite inputs emhass_config_soc_init and emhass_config_soc_final
    no longer exist anywhere under blueprint.input.
    """
    class BlueprintLoader(yaml.SafeLoader):
        pass

    BlueprintLoader.add_constructor("!input", lambda loader, node: loader.construct_scalar(node))

    with open("blueprints/automation/emhass_basic.yaml", "r", encoding="utf-8") as f:
        blueprint_yaml = yaml.load(f, Loader=BlueprintLoader)

    def collect_input_keys(input_dict):
        keys = set()
        for key, value in (input_dict or {}).items():
            keys.add(key)
            if isinstance(value, dict) and "input" in value and isinstance(value["input"], dict):
                keys.update(collect_input_keys(value["input"]))
        return keys

    all_input_keys = collect_input_keys(blueprint_yaml["blueprint"]["input"])
    assert "emhass_config_soc_init" not in all_input_keys
    assert "emhass_config_soc_final" not in all_input_keys
    assert "emhass_config_battery_target_state_of_charge" in all_input_keys
    assert "emhass_config_sensor_battery_state_of_charge" in all_input_keys


@pytest.mark.parametrize("now_iso, expected_steps, expected_num_lags", [
    ("2026-10-23T10:00:00+02:00", 96, 100),   # Standard 24h day (96 steps, 100 lags)
    ("2026-10-24T01:45:00+02:00", 96, 100),   # Before DST transition window (ends 2026-10-25 01:45+02:00 -> 96 steps)
    ("2026-10-24T04:00:00+02:00", 100, 100),  # DST fall-back horizon (25h day -> 100 steps, 100 lags)
    ("2026-10-24T10:00:00+02:00", 100, 100),  # DST fall-back horizon (25h day -> 100 steps, 100 lags)
    ("2026-03-28T10:00:00+01:00", 92, 100),   # DST spring-forward horizon (23h day -> 92 steps, 100 lags)
])
def test_emhass_basic_dst_horizon_and_lags(now_iso, expected_steps, expected_num_lags):
    """
    Verifies that emhass_basic dynamically calculates forecast list lengths (92, 96, or 100)
    across Daylight Saving Time transitions and sets num_lags to 100 (25h safe buffer).
    """
    mock_data = setup_basic_mock()
    mock_data["now"] = now_iso
    variables = load_blueprint_and_render_variables('blueprints/automation/emhass_basic.yaml', mock_data)
    context_raw = variables["context"]
    context_json = json.loads(context_raw) if isinstance(context_raw, str) else context_raw

    optim_payload = context_json["result"]["optim"]
    forecast_payload = context_json["result"]["forecast"]

    load_cost_list = optim_payload["load_cost_forecast"]
    if isinstance(load_cost_list, str):
        load_cost_list = json.loads(load_cost_list)
    pv_forecast_list = optim_payload["p_pv_forecast"]
    if isinstance(pv_forecast_list, str):
        pv_forecast_list = json.loads(pv_forecast_list)

    assert len(load_cost_list) == expected_steps
    assert len(pv_forecast_list) == expected_steps
    assert forecast_payload["num_lags"] == expected_num_lags


@pytest.mark.parametrize("now_iso, expected_head", [
    ("2026-03-14T10:00:00+01:00", [1200, 1200, 1500, 1500, 1000, 1000]),
    # Current 15-min slot 10:15-10:30 still belongs to the 10:00 Solcast period
    ("2026-03-14T10:15:00+01:00", [1200, 1500, 1500, 1000, 1000]),
    ("2026-03-14T10:40:00+01:00", [1500, 1500, 1000, 1000]),
])
def test_emhass_basic_example_pv_forecast_scaling_and_alignment(now_iso, expected_head):
    """
    Solcast pv_estimate is the mean power in kW of a 30-min period. The example input must
    pass it as W (x1000, no further doubling), split into two 15-min slots, and start at the
    current 15-min slot.
    """
    mock_data = setup_basic_mock()
    mock_data["now"] = now_iso
    variables = load_blueprint_and_render_variables('blueprints/automation/emhass_basic.yaml', mock_data)
    context_raw = variables["context"]
    context_json = json.loads(context_raw) if isinstance(context_raw, str) else context_raw

    pv_list = context_json["result"]["optim"]["p_pv_forecast"]
    if isinstance(pv_list, str):
        pv_list = json.loads(pv_list)
    pv_list = [float(v) for v in pv_list]

    assert pv_list[:len(expected_head)] == [float(v) for v in expected_head]
    # Remainder is zero-padded to the full horizon
    assert all(v == 0.0 for v in pv_list[len(expected_head):])
    assert len(pv_list) in (92, 96, 100)


@pytest.mark.parametrize(
    "set_use_battery, sensor_power_battery, sensor_battery_soc, trust_tier, expected_auto_enable, expected_trust_tier, expected_power_sensor, expected_soc_sensor",
    [
        # Case A: set_use_battery=True and both sensors configured -> auto-enabled
        (
            True,
            "sensor.scb_battery_power",
            "sensor.scb_battery_soc",
            "observe",
            True,
            "observe",
            "sensor.scb_battery_power",
            "sensor.scb_battery_soc",
        ),
        # Case B: set_use_battery=False and both sensors configured -> disabled
        (
            False,
            "sensor.scb_battery_power",
            "sensor.scb_battery_soc",
            "observe",
            False,
            "observe",
            "sensor.scb_battery_power",
            "sensor.scb_battery_soc",
        ),
        # Case C1: set_use_battery=True, power sensor empty -> disabled, falls back to default placeholder
        (
            True,
            "",
            "sensor.scb_battery_soc",
            "observe",
            False,
            "observe",
            "sensor.power_battery",
            "sensor.scb_battery_soc",
        ),
        # Case C2: set_use_battery=True, both sensors None -> disabled, falls back to default placeholders
        (
            True,
            None,
            None,
            "observe",
            False,
            "observe",
            "sensor.power_battery",
            "sensor.battery_state_of_charge",
        ),
        # Case D: trust_tier='suggest' -> preserved in save payload
        (
            True,
            "sensor.scb_battery_power",
            "sensor.scb_battery_soc",
            "suggest",
            True,
            "suggest",
            "sensor.scb_battery_power",
            "sensor.scb_battery_soc",
        ),
    ],
)
def test_emhass_basic_battery_identification_auto_enable(
    set_use_battery,
    sensor_power_battery,
    sensor_battery_soc,
    trust_tier,
    expected_auto_enable,
    expected_trust_tier,
    expected_power_sensor,
    expected_soc_sensor,
):
    """
    Verifies that set_use_battery_identification is automatically calculated (no input field)
    based on set_use_battery and both battery sensors being non-empty, and that save payload
    fields are properly populated.
    """
    mock_data = setup_basic_mock()
    mock_data["inputs"]["emhass_config_set_use_battery"] = set_use_battery
    mock_data["inputs"]["emhass_config_sensor_power_battery"] = sensor_power_battery
    mock_data["inputs"]["emhass_config_sensor_battery_state_of_charge"] = sensor_battery_soc
    mock_data["inputs"]["emhass_config_battery_identification_trust_tier"] = trust_tier

    variables = load_blueprint_and_render_variables("blueprints/automation/emhass_basic.yaml", mock_data)
    context_raw = variables["context"]
    context_json = json.loads(context_raw) if isinstance(context_raw, str) else context_raw
    save_payload = context_json["result"]["save"]

    assert save_payload["set_use_battery_identification"] is expected_auto_enable
    assert save_payload["battery_identification_trust_tier"] == expected_trust_tier
    assert save_payload["battery_identification_model_max_age"] == 24
    assert save_payload["sensor_power_battery"] == expected_power_sensor
    assert save_payload["sensor_battery_state_of_charge"] == expected_soc_sensor
    # Battery power sensor must NOT be added to sensor_replace_zero (charging power is negative!)
    assert expected_power_sensor not in save_payload["sensor_replace_zero"]


def test_emhass_basic_save_payload_parameters():
    """
    Verifies that the save payload includes var_model and the optimized instance parameters
    (inverter_efficiency_dc_ac=0.965, inverter_efficiency_ac_dc=0.965, weight_battery_discharge=0.02,
    set_use_adjusted_pv=False).
    """
    mock_data = setup_basic_mock()
    variables = load_blueprint_and_render_variables("blueprints/automation/emhass_basic.yaml", mock_data)
    context_raw = variables["context"]
    context_json = json.loads(context_raw) if isinstance(context_raw, str) else context_raw
    save_payload = context_json["result"]["save"]

    assert save_payload["var_model"] == "sensor.emhass_config_home_power_no_var_loads"
    assert save_payload["sensor_power_photovoltaics"] == "sensor.scb_sum_power_of_all_pv_dc_inputs"
    assert save_payload["sensor_replace_zero"] == [
        "sensor.scb_sum_power_of_all_pv_dc_inputs",
        "sensor.emhass_config_home_power_no_var_loads",
    ]
    assert save_payload["sensor_linear_interp"] == [
        "sensor.scb_sum_power_of_all_pv_dc_inputs",
        "sensor.emhass_config_home_power_no_var_loads",
    ]
    assert save_payload["cost_forecast_per_deferrable_load"] == [None] * 5
    assert float(save_payload["inverter_efficiency_dc_ac"]) == pytest.approx(0.965, 0.001)
    assert float(save_payload["inverter_efficiency_ac_dc"]) == pytest.approx(0.965, 0.001)
    assert float(save_payload["weight_battery_discharge"]) == pytest.approx(0.02, 0.001)
    assert save_payload["set_use_adjusted_pv"] is True  # example inputs enable adjusted PV (since 4b7da5a)


def _render_save_payload(input_overrides=None):
    mock_data = setup_basic_mock()
    if input_overrides:
        mock_data["inputs"].update(input_overrides)
    variables = load_blueprint_and_render_variables("blueprints/automation/emhass_basic.yaml", mock_data)
    context_raw = variables["context"]
    context_json = json.loads(context_raw) if isinstance(context_raw, str) else context_raw
    return context_json["result"]["save"]


def test_emhass_basic_adjusted_pv_model_max_age_default():
    """The blueprint default (24 h) is sent when the input is not overridden."""
    save_payload = _render_save_payload()
    assert int(save_payload["adjusted_pv_model_max_age"]) == 24


def test_emhass_basic_adjusted_pv_model_max_age_override():
    """An overridden adjusted_pv_model_max_age input reaches the payload."""
    save_payload = _render_save_payload({"emhass_config_adjusted_pv_model_max_age": 48})
    assert int(save_payload["adjusted_pv_model_max_age"]) == 48


def test_emhass_basic_set_use_adjusted_pv_enabled():
    """Enabling set_use_adjusted_pv via the input is forwarded as True."""
    save_payload = _render_save_payload({"emhass_config_set_use_adjusted_pv": True})
    assert save_payload["set_use_adjusted_pv"] is True


def test_emhass_basic_adjusted_pv_model_and_threshold_passthrough():
    """Regression model and solar elevation threshold arrive unchanged."""
    save_payload = _render_save_payload({
        "emhass_config_adjusted_pv_regression_model": "RandomForestRegressor",
        "emhass_config_adjusted_pv_solar_elevation_threshold": 15,
    })
    assert save_payload["adjusted_pv_regression_model"] == "RandomForestRegressor"
    assert float(save_payload["adjusted_pv_solar_elevation_threshold"]) == pytest.approx(15)

    default_payload = _render_save_payload()
    assert default_payload["adjusted_pv_regression_model"] == "LassoRegression"
    assert float(default_payload["adjusted_pv_solar_elevation_threshold"]) == pytest.approx(10)


def test_emhass_basic_compute_curtailment_in_payload():
    """compute_curtailment stays in the payload (needed to filter curtailed training data)."""
    save_payload = _render_save_payload()
    assert "compute_curtailment" in save_payload
    assert save_payload["compute_curtailment"] is True
    # No custom curtailment sensor input: EMHASS default sensor.p_pv_curtailment applies.
    assert "custom_pv_curtailment_id" not in save_payload






@pytest.mark.parametrize("now_iso, battery_soc, expected_soc_final", [
    ("2026-12-15T12:00:00+01:00", "45", 0.35),  # Winter, low SoC
    ("2026-12-15T12:00:00+01:00", "90", 0.35),  # Winter: no coupling to the current SoC
    ("2027-02-28T22:00:00+01:00", "20", 0.35),  # Winter (February)
    ("2026-10-23T22:00:00+02:00", "30", 0.35),  # Winter profile starts in October
    ("2026-03-14T12:00:00+01:00", "45", 0.35),  # Winter profile ends after March
    ("2026-04-14T12:00:00+02:00", "45", 0.3),   # Summer
    ("2026-07-14T12:00:00+02:00", "90", 0.3),   # Summer: no coupling to the current SoC
])
def test_emhass_basic_example_soc_final_seasonal_profile(now_iso, battery_soc, expected_soc_final):
    """
    The example instance uses a fixed seasonal end-of-horizon target (winter Oct-Mar 0.35, summer 0.3)
    that is independent of the current SoC, so the plan is free to net-discharge.
    """
    mock_data = setup_basic_mock(overrides={"sensor.scb_battery_soc": battery_soc})
    mock_data["now"] = now_iso
    variables = load_blueprint_and_render_variables('blueprints/automation/emhass_basic.yaml', mock_data)
    context_raw = variables["context"]
    context_json = json.loads(context_raw) if isinstance(context_raw, str) else context_raw
    optim_payload = context_json["result"]["optim"]
    save_payload = context_json["result"]["save"]

    assert float(optim_payload["soc_final"]) == pytest.approx(expected_soc_final, 0.001)
    assert float(save_payload["battery_target_state_of_charge"]) == pytest.approx(expected_soc_final, 0.001)
