import os
import pytest
import json
import yaml
from ha_mock import load_example_inputs, load_blueprint_and_render_variables, HomeAssistantMockEnv

BLUEPRINT_PATH = 'blueprints/automation/emhass_basic.yaml'
EXAMPLE_AUTOMATION_PATH = 'examples/blueprints/emhass_basic_blueprint.yaml'
EXAMPLE_CONFIG_PATH = 'examples/emhass.json'
PRICE_TIER_PATH = 'examples/custom_template_energy_price_tier.yaml'
MOCK_PATH = 'tests/mocks/emhass_basic_mock.json'

TARGET_SOC_INPUT = "emhass_config_battery_target_state_of_charge"
MINIMUM_SOC_INPUT = "emhass_config_battery_minimum_state_of_charge"
FORECAST_LENGTH_INPUT = "emhass_config_forecast_min_length"

KEPT_OVERWRITE_INPUTS = {
    "emhass_config_sensor_battery_state_of_charge",
    "emhass_config_mlforecaster_payload_overwrite",
    TARGET_SOC_INPUT,
    MINIMUM_SOC_INPUT,
    FORECAST_LENGTH_INPUT,
}

# Former input of the blueprint before 6e8148e, existing automations still contain such a template
SEASONAL_TARGET_SOC_TEMPLATE = (
    "{%- set current_month = now().month -%} "
    "{%- set winter_months = [10, 11, 12, 1, 2, 3] -%} "
    "{%- set winter_target_soc = 0.35 -%} "
    "{%- set summer_target_soc = 0.3 -%} "
    "{%- if current_month in winter_months -%} "
    "{{ winter_target_soc }} "
    "{%- else -%} "
    "{{ summer_target_soc }} "
    "{%- endif -%}"
)

KEPT_INPUTS = KEPT_OVERWRITE_INPUTS | {
    # Timer and logging
    "enable_publish_timer",
    "publish_minutes_timer",
    "enable_forecast_timer",
    "forecast_timer_hours",
    "forecast_timer_minutes",
    "automation_trace_count",
    "automation_started_manually",
    "automation_logger_level",
    "enable_optim_failure_notification",
    "notify_group_name",
    # Loads
    "list_emhass_deferrable_loads",
    # Runtime
    "emhass_config_load_cost_forecast",
    "emhass_config_p_pv_forecast",
    # Connection
    "emhass_rest_name",
    "emhass_protocol",
    "emhass_host",
    "emhass_port",
    "emhass_api_publish",
    "emhass_api_optim",
    "emhass_api_ml",
}


def setup_basic_mock(overrides=None, trigger=None):
    """
    Helper function to load the base emhass_basic configuration
    and apply specific state / trigger overrides for concise testing.
    """
    with open(MOCK_PATH, 'r') as f:
        mock_data = json.load(f)

    # Apply base emhass_basic example overrides First
    example_inputs = load_example_inputs(EXAMPLE_AUTOMATION_PATH)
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


def render_context(mock_data):
    variables = load_blueprint_and_render_variables(BLUEPRINT_PATH, mock_data)
    context_raw = variables["context"]
    return json.loads(context_raw) if isinstance(context_raw, str) else context_raw


def as_list(value):
    return json.loads(value) if isinstance(value, str) else value


def load_blueprint_yaml():
    class BlueprintLoader(yaml.SafeLoader):
        pass

    BlueprintLoader.add_constructor("!input", lambda loader, node: loader.construct_scalar(node))

    with open(BLUEPRINT_PATH, "r", encoding="utf-8") as f:
        return yaml.load(f, Loader=BlueprintLoader)


def collect_inputs(input_dict):
    """Returns all inputs (without groups) as {name: (group, schema)}."""
    inputs = {}
    for key, value in (input_dict or {}).items():
        if isinstance(value, dict) and isinstance(value.get("input"), dict):
            for name, (_, schema) in collect_inputs(value["input"]).items():
                inputs[name] = (key, schema)
        else:
            inputs[key] = (None, value)
    return inputs


def load_example_config():
    assert os.path.exists(EXAMPLE_CONFIG_PATH), f"{EXAMPLE_CONFIG_PATH} is missing"
    with open(EXAMPLE_CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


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
        # Publish only needs the load count, everything else comes from the EMHASS configuration
        assert context_json["result"]["publish"] == {"number_of_deferrable_loads": 5}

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


def test_emhass_basic_optim_payload_has_no_obsolete_keys():
    """
    EMHASS reads only pv_power_forecast; the other names do not occur in its source.
    soc_final must always be sent together with soc_init.
    """
    optim_payload = render_context(setup_basic_mock())["result"]["optim"]

    for key in ("p_pv_forecast", "force_update_data", "get_data_from_home_assistant"):
        assert key not in optim_payload
    for key in ("soc_init", "soc_final", "load_cost_forecast", "pv_power_forecast"):
        assert key in optim_payload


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


def test_emhass_basic_soc_final_default_without_input():
    """Without the target SoC input soc_final is 0.35, independent of season and current SoC."""
    cases = [
        ("2026-12-15T12:00:00+01:00", "20"),
        ("2026-12-15T12:00:00+01:00", "90"),
        ("2026-07-14T12:00:00+02:00", "20"),
        ("2026-07-14T12:00:00+02:00", "90"),
    ]
    for now_iso, battery_soc in cases:
        mock_data = setup_basic_mock(overrides={"sensor.scb_battery_soc": battery_soc})
        mock_data["now"] = now_iso
        mock_data["inputs"].pop(TARGET_SOC_INPUT, None)
        optim_payload = render_context(mock_data)["result"]["optim"]

        assert float(optim_payload["soc_final"]) == pytest.approx(0.35, 0.001), (now_iso, battery_soc)


@pytest.mark.parametrize("target_input, expected_soc_final", [
    ("0.6", 0.6),
    (0.6, 0.6),
    # A real zero is a valid value and must not be replaced by the fallback
    (0, 0.0),
    # Limited to [0.0, 1.0]
    ("1.5", 1.0),
    ("-0.1", 0.0),
    # Rounded to 2 decimals
    ("0.456", 0.46),
    # Empty, None and non-numeric input fall back to 0.35
    ("", 0.35),
    (None, 0.35),
    ("abc", 0.35),
], ids=["string", "float", "zero", "above_one", "below_zero", "rounded", "empty", "none", "non_numeric"])
def test_emhass_basic_soc_final_from_input(target_input, expected_soc_final):
    """soc_final follows the target SoC input and is always sent."""
    mock_data = setup_basic_mock()
    mock_data["inputs"][TARGET_SOC_INPUT] = target_input

    optim_payload = render_context(mock_data)["result"]["optim"]

    assert float(optim_payload["soc_final"]) == pytest.approx(expected_soc_final, abs=0.0001)


@pytest.mark.parametrize("now_iso, expected_soc_final", [
    ("2026-12-15T12:00:00+01:00", 0.35),
    ("2026-07-14T12:00:00+02:00", 0.3),
], ids=["december", "july"])
def test_emhass_basic_soc_final_from_template(now_iso, expected_soc_final):
    """The target SoC input accepts a Jinja2 template, such as the former seasonal one."""
    mock_data = setup_basic_mock()
    mock_data["now"] = now_iso
    mock_data["inputs"][TARGET_SOC_INPUT] = SEASONAL_TARGET_SOC_TEMPLATE

    optim_payload = render_context(mock_data)["result"]["optim"]

    assert float(optim_payload["soc_final"]) == pytest.approx(expected_soc_final, abs=0.0001)


def test_emhass_basic_soc_final_is_not_raised_to_minimum():
    """A target below the minimum SoC is sent unchanged."""
    mock_data = setup_basic_mock()
    mock_data["inputs"][TARGET_SOC_INPUT] = "0.3"
    mock_data["inputs"][MINIMUM_SOC_INPUT] = 0.5

    optim_payload = render_context(mock_data)["result"]["optim"]

    assert float(optim_payload["soc_final"]) == pytest.approx(0.3, abs=0.0001)


@pytest.mark.parametrize("minimum_input, battery_soc_state, expected_soc_init", [
    (0.2, "15", 0.2),
    (0.2, "50", 0.5),
    (0.2, "unavailable", 0.2),
    # Empty and None fall back to 0.1
    ("", "5", 0.1),
    (None, "5", 0.1),
    ("", "unavailable", 0.1),
    (None, "unavailable", 0.1),
    # A real zero is a valid value
    (0, "5", 0.05),
    # Limited to [0.0, 1.0] and rounded to 2 decimals
    (1.5, "50", 1.0),
    (-0.1, "5", 0.05),
    (0.256, "5", 0.26),
], ids=[
    "below_minimum", "above_minimum", "sensor_unavailable", "empty", "none",
    "empty_unavailable", "none_unavailable", "zero", "above_one", "below_zero", "rounded",
])
def test_emhass_basic_soc_init_uses_minimum_input(minimum_input, battery_soc_state, expected_soc_init):
    """The minimum SoC input is the lower limit and the fallback of soc_init."""
    mock_data = setup_basic_mock(overrides={"sensor.scb_battery_soc": battery_soc_state})
    mock_data["inputs"][MINIMUM_SOC_INPUT] = minimum_input

    optim_payload = render_context(mock_data)["result"]["optim"]

    assert float(optim_payload["soc_init"]) == pytest.approx(expected_soc_init, abs=0.0001)


@pytest.mark.parametrize(
    "battery_soc_state, soc_sensor_input, expected_soc_init",
    [
        # Normal SoC values (1:1 mapping, rounded to 2 decimal places)
        ("43", "sensor.scb_battery_soc", 0.43),
        ("75.4", "sensor.scb_battery_soc", 0.75),
        # Below the hardware floor -> clamped (prevents LP infeasibility)
        ("9", "sensor.scb_battery_soc", 0.1),
        # Boundary clamping
        ("105", "sensor.scb_battery_soc", 1.0),
        ("-5", "sensor.scb_battery_soc", 0.1),
        # Unknown / unavailable sensor state -> fallback to the hardware floor
        ("unknown", "sensor.scb_battery_soc", 0.1),
        ("unavailable", "sensor.scb_battery_soc", 0.1),
        # Empty / None sensor input or missing sensor -> fallback to the hardware floor
        ("50", "", 0.1),
        ("50", None, 0.1),
        ("50", "sensor.does_not_exist", 0.1),
    ],
)
def test_emhass_basic_soc_init_auto_calculation(battery_soc_state, soc_sensor_input, expected_soc_init):
    """
    Verifies that soc_init is automatically derived 1:1 from emhass_config_sensor_battery_state_of_charge,
    clamped to [0.1, 1.0] with fallback to 0.1.
    """
    mock_data = setup_basic_mock(overrides={"sensor.scb_battery_soc": battery_soc_state})
    mock_data["inputs"]["emhass_config_sensor_battery_state_of_charge"] = soc_sensor_input

    optim_payload = render_context(mock_data)["result"]["optim"]

    assert float(optim_payload["soc_init"]) == pytest.approx(expected_soc_init, 0.001)


def test_emhass_basic_input_list():
    """The blueprint offers exactly the runtime, timer, logging and connection inputs."""
    inputs = collect_inputs(load_blueprint_yaml()["blueprint"]["input"])

    assert set(inputs) == KEPT_INPUTS
    for name in KEPT_OVERWRITE_INPUTS:
        assert inputs[name][0] == "grid_emhass_overwrite_config", name


def test_emhass_basic_has_no_config_save():
    """The EMHASS configuration is maintained in the EMHASS UI, the blueprint must not write it."""
    with open(BLUEPRINT_PATH, "r", encoding="utf-8") as f:
        assert "set-config" not in f.read()

    blueprint = load_blueprint_yaml()
    assert "save" not in [trigger.get("id") for trigger in blueprint["triggers"]]

    inputs = collect_inputs(blueprint["blueprint"]["input"])
    manual_options = inputs["automation_started_manually"][1]["selector"]["select"]["options"]
    assert "save" not in [option["value"] for option in manual_options]

    mock_data = setup_basic_mock()
    mock_data["inputs"]["automation_started_manually"] = "all"
    assert "save" not in render_context(mock_data)["result"]


def test_emhass_basic_manual_start_all_action_order():
    """A manual start with 'all' runs exactly Forecast, Optimization (5 s delay) and Publish."""
    mock_data = setup_basic_mock()
    mock_data["inputs"]["automation_started_manually"] = "all"

    actions = render_context(mock_data)["automation"]["actions_to_run"]

    assert [action["name"] for action in actions] == ["Forecast", "Optimization", "Publish"]
    assert actions[1]["delay"] == 5


@pytest.mark.parametrize("cost_input, pv_input, expected_cost, expected_pv", [
    # Short lists: cost repeats the last value, PV is filled with zeros
    ("[0.1, 0.2, 0.3]", "[100, 200]",
     [0.1, 0.2, 0.3] + [0.3] * 297, [100, 200] + [0] * 298),
    # A single number becomes a list of the minimum length
    ("0.25", "500", [0.25] * 300, [500] * 300),
    # Longer lists stay unchanged
    (json.dumps([i / 100 for i in range(400)]), json.dumps(list(range(400))),
     [i / 100 for i in range(400)], list(range(400))),
], ids=["short_lists", "single_number", "longer_than_minimum"])
def test_emhass_basic_forecast_list_padding(cost_input, pv_input, expected_cost, expected_pv):
    """Forecast lists without time step have at least 300 entries and keep their leading entries."""
    mock_data = setup_basic_mock()
    mock_data["inputs"]["emhass_config_load_cost_forecast"] = cost_input
    mock_data["inputs"]["emhass_config_p_pv_forecast"] = pv_input

    optim_payload = render_context(mock_data)["result"]["optim"]

    assert as_list(optim_payload["load_cost_forecast"]) == expected_cost
    assert as_list(optim_payload["pv_power_forecast"]) == expected_pv


@pytest.mark.parametrize("length_input, cost_input, pv_input, expected_cost, expected_pv", [
    # Short lists: cost repeats the last value, PV is filled with zeros
    (400, "[0.1, 0.2, 0.3]", "[100, 200]",
     [0.1, 0.2, 0.3] + [0.3] * 397, [100, 200] + [0] * 398),
    # A single number becomes a list of the minimum length
    (400, "0.25", "500", [0.25] * 400, [500] * 400),
    # Longer lists stay unchanged
    (400, json.dumps([i / 100 for i in range(450)]), json.dumps(list(range(450))),
     [i / 100 for i in range(450)], list(range(450))),
    # Empty and None fall back to 300
    ("", "0.25", "500", [0.25] * 300, [500] * 300),
    (None, "0.25", "500", [0.25] * 300, [500] * 300),
], ids=["short_lists", "single_number", "longer_than_minimum", "empty", "none"])
def test_emhass_basic_forecast_min_length_input(length_input, cost_input, pv_input, expected_cost, expected_pv):
    """Forecast lists are padded to the length given by the input."""
    mock_data = setup_basic_mock()
    mock_data["inputs"][FORECAST_LENGTH_INPUT] = length_input
    mock_data["inputs"]["emhass_config_load_cost_forecast"] = cost_input
    mock_data["inputs"]["emhass_config_p_pv_forecast"] = pv_input

    optim_payload = render_context(mock_data)["result"]["optim"]

    assert as_list(optim_payload["load_cost_forecast"]) == expected_cost
    assert as_list(optim_payload["pv_power_forecast"]) == expected_pv


@pytest.mark.parametrize("name, default, selector", [
    (TARGET_SOC_INPUT, "0.35", {"text": {"multiline": True}}),
    (MINIMUM_SOC_INPUT, 0.1, {"number": {"min": 0.0, "max": 1.0, "step": 0.01, "mode": "box"}}),
    (FORECAST_LENGTH_INPUT, 300, {"number": {"min": 24, "max": 2000, "step": 1, "mode": "box"}}),
], ids=["target_soc", "minimum_soc", "forecast_length"])
def test_emhass_basic_new_input_schema(name, default, selector):
    """The three inputs have a default and a matching selector, and the example automation sets them."""
    inputs = collect_inputs(load_blueprint_yaml()["blueprint"]["input"])

    assert name in inputs
    schema = inputs[name][1]
    assert schema["default"] == default
    assert schema["selector"] == selector
    assert load_example_inputs(EXAMPLE_AUTOMATION_PATH).get(name) == default


@pytest.mark.parametrize("now_iso, overwrite, expected", [
    # 2026-03-16 is a Monday, 2026-03-14 a Saturday
    ("2026-03-16T10:00:00+01:00", "", {"num_lags": 100, "perform_backtest": True}),
    ("2026-03-14T10:00:00+01:00", "", {"num_lags": 100, "perform_backtest": False}),
    ("2026-03-14T10:00:00+01:00",
     '{"split_date_delta": "60h", "sklearn_model": "GradientBoostingRegressor"}',
     {"num_lags": 100, "perform_backtest": False,
      "split_date_delta": "60h", "sklearn_model": "GradientBoostingRegressor"}),
    ("2026-03-14T10:00:00+01:00", '{"num_lags": 72}', {"num_lags": 72, "perform_backtest": False}),
], ids=["monday_default", "saturday_default", "example_input", "own_num_lags"])
def test_emhass_basic_ml_forecast_payload(now_iso, overwrite, expected):
    """The ML payload holds only num_lags and perform_backtest plus the user overwrite."""
    mock_data = setup_basic_mock()
    mock_data["now"] = now_iso
    mock_data["inputs"]["emhass_config_mlforecaster_payload_overwrite"] = overwrite

    assert render_context(mock_data)["result"]["forecast"] == expected


@pytest.mark.parametrize("now_iso", [
    "2026-10-23T10:00:00+02:00",  # Standard 24h day
    "2026-10-24T01:45:00+02:00",  # Before DST transition window
    "2026-10-24T04:00:00+02:00",  # DST fall-back horizon (25h day)
    "2026-10-24T10:00:00+02:00",  # DST fall-back horizon (25h day)
    "2026-03-28T10:00:00+01:00",  # DST spring-forward horizon (23h day)
])
def test_emhass_basic_dst_horizon_and_lags(now_iso):
    """
    Verifies that the forecast lists cover the 25h day across Daylight Saving Time transitions
    and that num_lags is 100 (25h safe buffer).
    """
    mock_data = setup_basic_mock()
    mock_data["now"] = now_iso
    result = render_context(mock_data)["result"]

    assert len(as_list(result["optim"]["load_cost_forecast"])) >= 100
    assert len(as_list(result["optim"]["pv_power_forecast"])) >= 100
    assert result["forecast"]["num_lags"] == 100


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
    pv_list = as_list(render_context(mock_data)["result"]["optim"]["pv_power_forecast"])
    pv_list = [float(v) for v in pv_list]

    assert pv_list[:len(expected_head)] == [float(v) for v in expected_head]
    # Remainder is zero-padded to the minimum length
    assert all(v == 0.0 for v in pv_list[len(expected_head):])
    assert len(pv_list) == 300


@pytest.mark.parametrize("source", ["example_automation", "mock"])
def test_emhass_basic_provided_inputs_exist_in_blueprint(source):
    """The example automation and the test mock only set inputs the blueprint knows."""
    if source == "mock":
        with open(MOCK_PATH, "r") as f:
            provided = json.load(f)["inputs"]
    else:
        provided = load_example_inputs(EXAMPLE_AUTOMATION_PATH)

    known = collect_inputs(load_blueprint_yaml()["blueprint"]["input"])
    assert set(provided) - set(known) == set()


def test_emhass_example_config_matches_blueprint():
    """examples/emhass.json is a credential-free copy of the live configuration and fits the blueprint."""
    config = load_example_config()

    def all_keys(node):
        if isinstance(node, dict):
            for key, value in node.items():
                yield key
                yield from all_keys(value)
        elif isinstance(node, list):
            for item in node:
                yield from all_keys(item)

    forbidden = ("password", "token", "secret", "api_key", "username", "latitude", "longitude")
    assert [key for key in all_keys(config) if any(part in key.lower() for part in forbidden)] == []

    example_inputs = load_example_inputs(EXAMPLE_AUTOMATION_PATH)
    assert config["number_of_deferrable_loads"] == len(example_inputs["list_emhass_deferrable_loads"])

    inputs = collect_inputs(load_blueprint_yaml()["blueprint"]["input"])
    for config_key, input_name in (
        ("battery_target_state_of_charge", TARGET_SOC_INPUT),
        ("battery_minimum_state_of_charge", MINIMUM_SOC_INPUT),
    ):
        assert input_name in inputs, input_name
        assert config[config_key] == pytest.approx(float(inputs[input_name][1]["default"])), config_key
        assert input_name in example_inputs, input_name
        assert config[config_key] == pytest.approx(float(example_inputs[input_name])), config_key


def test_emhass_example_config_matches_price_tier_constants():
    """Efficiencies and discharge weight of the price tier sensor follow the EMHASS configuration."""
    config = load_example_config()
    with open(PRICE_TIER_PATH, "r", encoding="utf-8") as f:
        constants = yaml.safe_load(f)[0]["variables"]

    for key in (
        "battery_charge_efficiency",
        "battery_discharge_efficiency",
        "inverter_efficiency_ac_dc",
        "inverter_efficiency_dc_ac",
        "weight_battery_discharge",
    ):
        assert config[key] == pytest.approx(constants[key]), key
