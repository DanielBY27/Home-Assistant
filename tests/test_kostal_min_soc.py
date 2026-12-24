import glob
import json
import re

import pytest
import yaml

from ha_mock import load_blueprint_and_render_variables, load_scenario, assert_scenario_result

BLUEPRINT_PATH = 'blueprints/automation/emhass_kostal_min_soc_controller.yaml'
EXAMPLE_PATH = 'examples/blueprints/emhass_kostal_min_soc_controller.yaml'
SCENARIO_PATH = 'tests/scenarios/kostal_min_soc/*.json'
scenarios = sorted(glob.glob(SCENARIO_PATH))

@pytest.mark.parametrize("scenario_file", scenarios)
def test_kostal_min_soc_scenarios(scenario_file):
    """Dynamically run all Kostal Min SoC Controller scenarios."""
    mock_data, expected = load_scenario(scenario_file)
    variables = load_blueprint_and_render_variables(BLUEPRINT_PATH, mock_data)

    assert_scenario_result(variables, expected, scenario_file)


# --------------------------------
# --- Blueprint input contract
# --------------------------------

ALL_MONTHS = [str(month) for month in range(1, 13)]
WINTER_MONTHS = ["11", "12", "1", "2"]
MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July",
               "August", "September", "October", "November", "December"]
TIERS = {"LOW_COST": "low_cost", "MODERATE": "moderate", "HIGH_COST": "high_cost"}


def _tier_inputs(prefix, allow_grid, hold_months, allow_window, force_hold_months):
    return {
        f"{prefix}_allow_grid_charge": ("Allow Grid Charging", allow_grid),
        f"{prefix}_hold_months": ("Allow Battery Hold in Months", hold_months),
        f"{prefix}_allow_force_window": ("Allow Force Charging Window", allow_window),
        f"{prefix}_force_hold_months": ("Force Battery Hold in Months", force_hold_months),
    }


# Ordered list of (section name, {input key: (UI name, default)})
EXPECTED_SECTIONS = [
    ("Kostal & Battery Configuration", {
        "battery_soc_sensor": ("Battery SoC Sensor", "sensor.scb_battery_soc"),
        "battery_min_soc_number": ("Battery Minimum SoC Number Entity", "number.scb_battery_min_soc"),
        "battery_usage_mode_select": ("Battery Usage Mode Select Entity", "select.battery_charging_usage_mode"),
        "energy_manager_state_sensor": ("Energy Manager State Sensor", "sensor.scb_energy_manager_state"),
        "home_power_sensor": ("Household Power Sensor", "sensor.scb_home_power"),
        "home_power_from_grid_sensor": ("Household Power From Grid Sensor", "sensor.scb_home_power_from_grid"),
        "pv_power_sensors": ("PV String DC Power Sensors", ["sensor.scb_dc1_power", "sensor.scb_dc2_power"]),
        "winter_recovery_soc": ("Winter Recovery Target SoC (%)", 25),
        "hardware_floor_soc": ("Hardware Minimum SoC Floor (%)", 10),
        "max_protect_soc": ("Maximum Protect SoC (%)", 85),
    }),
    ("EMHASS Sensors & Configuration", {
        "battery_status_helper": ("Battery EMHASS Status Helper", "input_select.pv_battery_emhass_status"),
        "pv_forecast_remaining_today_sensor": ("EMHASS Remaining PV Today Sensor", "sensor.pv_forecast_remaining_today_emhass"),
        "emhass_p_batt_forecast_sensor": ("EMHASS Battery Power Forecast Sensor", "sensor.p_batt_forecast"),
        "emhass_soc_batt_forecast_sensor": ("EMHASS Battery SoC Forecast Sensor", "sensor.soc_batt_forecast"),
        "emhass_p_pv_forecast_sensor": ("EMHASS PV Forecast Sensor", "sensor.p_pv_forecast"),
        "emhass_p_load_forecast_sensor": ("EMHASS Load Forecast Sensor", "sensor.p_load_forecast"),
        "emhass_p_grid_forecast_sensor": ("EMHASS Grid Power Forecast Sensor", "sensor.p_grid_forecast"),
        "emhass_hold_power_threshold": ("EMHASS Hold Power Threshold (W)", 50),
        "home_power_base_sensor": ("Household Base Load Power Sensor", "sensor.emhass_config_home_power_no_var_loads"),
        "energy_price_tier_sensor": ("Energy Price Tier Sensor", "sensor.energy_price_tier"),
    }),
    ("Min SoC Configuration", {
        "load_peak_protect_enabled": ("Enable Load Peak Protection", True),
        "load_peak_threshold_w": ("Load Peak Protection Threshold (W)", 3000),
        "min_hold_minutes": ("Minimum Hold Time (min)", 10),
        "force_window_enabled": ("Enable Force Charging Time Window", False),
        "force_window_start": ("Force Charging Window Start", "2026-01-01 00:00:00"),
        "force_window_end": ("Force Charging Window End", "2026-01-01 00:00:00"),
    }),
    ("Solar Abundance & Opportunity Charging", {
        "abundance_min_pv_power": ("Abundance Minimum PV Power (W)", 2500),
        "abundance_min_pv_forecast_kwh": ("Abundance Minimum EMHASS PV Remaining (kWh)", 12.0),
        "abundance_min_forecast_soc": ("Abundance Minimum Forecast SoC (%)", 80.0),
        "opportunity_charge_enabled": ("Enable Opportunity Grid Charging", True),
        "opportunity_min_deficit_soc": ("Opportunity Minimum SoC Deficit (%)", 10),
        "opportunity_min_pv_deficit_w": ("Opportunity Minimum PV Deficit (W)", 500),
        "opportunity_max_pv_forecast_kwh": ("Opportunity Maximum EMHASS PV Remaining (kWh)", 8.0),
    }),
    ("Price Tier LOW_COST", _tier_inputs("low_cost", True, ALL_MONTHS, True, WINTER_MONTHS)),
    ("Price Tier MODERATE", _tier_inputs("moderate", True, ALL_MONTHS, True, [])),
    ("Price Tier HIGH_COST", _tier_inputs("high_cost", False, WINTER_MONTHS, False, [])),
    ("Logging & Trace Configuration", {
        "automation_logger_level": ("Automation Logger Level", "INFO"),
        "automation_trace_count": ("Number of Traces", 10),
    }),
]
EXPECTED_INPUTS = {key: spec for _, inputs in EXPECTED_SECTIONS for key, spec in inputs.items()}
REMOVED_INPUTS = ["pv_dc1_power_sensor", "pv_dc2_power_sensor", "allowed_charge_price_tiers", "abundance_min_soc"]
MONTH_INPUTS = [f"{prefix}_{suffix}" for prefix in TIERS.values() for suffix in ("hold_months", "force_hold_months")]


class _InputRef(str):
    """Marks a value that was loaded from an !input tag."""


class _BlueprintLoader(yaml.SafeLoader):
    pass


_BlueprintLoader.add_constructor('!input', lambda loader, node: _InputRef(loader.construct_scalar(node)))


def _load_blueprint():
    with open(BLUEPRINT_PATH, 'r', encoding='utf-8') as f:
        return yaml.load(f, Loader=_BlueprintLoader)


def _sections():
    return list(_load_blueprint()["blueprint"]["input"].values())


def _inputs():
    return {key: spec for section in _sections() for key, spec in section["input"].items()}


def _get_input(key):
    inputs = _inputs()
    assert key in inputs, f"Input '{key}' is missing in the blueprint"
    return inputs[key]


def _input_refs(node):
    if isinstance(node, _InputRef):
        return {str(node)}
    if isinstance(node, dict):
        return set().union(*(_input_refs(v) for v in node.values()))
    if isinstance(node, list):
        return set().union(*(_input_refs(v) for v in node))
    return set()


def test_section_names_and_order():
    assert [section["name"] for section in _sections()] == [name for name, _ in EXPECTED_SECTIONS]


@pytest.mark.parametrize("section_name,expected_inputs", EXPECTED_SECTIONS, ids=[name for name, _ in EXPECTED_SECTIONS])
def test_section_contains_expected_inputs(section_name, expected_inputs):
    sections = {section["name"]: section["input"] for section in _sections()}
    assert section_name in sections, f"Section '{section_name}' is missing in the blueprint"
    assert set(sections[section_name]) == set(expected_inputs)


@pytest.mark.parametrize("key", EXPECTED_INPUTS)
def test_input_name_and_default(key):
    name, default = EXPECTED_INPUTS[key]
    spec = _get_input(key)
    assert spec["name"] == name
    actual = spec["default"]
    if key in MONTH_INPUTS:
        # The order of the months has no meaning, the type (string) does
        assert sorted(actual) == sorted(default)
    else:
        assert actual == default and isinstance(actual, bool) == isinstance(default, bool)


@pytest.mark.parametrize("key", REMOVED_INPUTS)
def test_removed_inputs_are_gone(key):
    assert key not in _inputs()
    assert key not in _input_refs(_load_blueprint())


def test_input_references_match_declared_inputs():
    """HA rejects undeclared !input references, unused inputs would have no effect."""
    assert _input_refs(_load_blueprint()) == set(_inputs())


@pytest.mark.parametrize("key", MONTH_INPUTS)
def test_month_selector(key):
    selector = _get_input(key)["selector"]["select"]
    assert selector["multiple"] is True
    options = {option["value"]: option["label"] for option in selector["options"]}
    assert options == dict(zip(ALL_MONTHS, MONTH_NAMES))


def test_pv_power_sensors_selector_and_warning():
    spec = _get_input("pv_power_sensors")
    assert spec["selector"]["entity"]["multiple"] is True
    assert "sensor.scb_solar_power" in spec["description"]


def test_min_hold_minutes_selector():
    selector = _get_input("min_hold_minutes")["selector"]["number"]
    assert (selector["min"], selector["max"], selector["step"]) == (0, 60, 5)


def test_hold_threshold_description_is_not_marked_as_unused():
    assert "no longer used" not in _get_input("emhass_hold_power_threshold")["description"].lower()


@pytest.mark.parametrize("key", ["high_cost_allow_grid_charge", "high_cost_allow_force_window"])
def test_high_cost_charging_mentions_modbus_writer(key):
    description = _get_input(key)["description"]
    assert "modbus writer" in description.lower()
    for writer_input in ("allowed_charge_price_tiers", "start_condition", "stop_condition"):
        assert writer_input in description


def test_blueprint_name_and_variable_version_match():
    blueprint = _load_blueprint()
    version = re.search(r"\((v[\d-]+)\)", blueprint["blueprint"]["name"]).group(1)
    assert blueprint["variables"]["blueprint_version"] == version


# --------------------------------
# --- Trace, log and example instance
# --------------------------------

EXISTING_CONTEXT_KEYS = {
    "state", "target_soc", "current_min_setting", "need_soc_update", "target_battery_status",
    "current_battery_status", "need_status_update", "need_usage_mode_update", "recovery_active",
    "winter_recovery_charge", "in_force_window", "is_force_window_charge", "is_load_peak", "net_home_load",
    "protect_battery_for_peak", "has_solar_abundance", "is_emhass_grid_charge", "emhass_grid_to_batt_w",
    "is_opportunity_charge", "pv_deficit", "soc_deficit", "emhass_grid_charge_soc", "opportunity_charge_soc",
    "load_peak_protect_soc", "tariff_protect_soc", "emhass_hold_soc", "emhass_protect_soc",
}
NEW_CONTEXT_KEYS = {
    "price_tier", "allow_grid_charge", "allow_force_window", "is_force_hold_month", "is_hold_month",
    "is_emhass_hold", "has_pv_abundance", "requested_soc", "release_deferred",
}


def _render_context():
    mock_data, _ = load_scenario('tests/scenarios/kostal_min_soc/no_redundant_write.json')
    context = load_blueprint_and_render_variables(BLUEPRINT_PATH, mock_data)["context"]
    return json.loads(context) if isinstance(context, str) else context


def test_existing_trace_fields_are_kept():
    assert EXISTING_CONTEXT_KEYS - set(_render_context()) == set()


def test_new_trace_fields_exist():
    assert NEW_CONTEXT_KEYS - set(_render_context()) == set()


def test_emhass_wants_hold_is_replaced():
    assert "emhass_wants_hold" not in _render_context()


def test_info_log_line_contains_tier_and_release_deferred():
    with open(BLUEPRINT_PATH, 'r', encoding='utf-8') as f:
        info_lines = [line for line in f if "[INFO]" in line]
    assert len(info_lines) == 1
    assert "price_tier" in info_lines[0]
    assert "release_deferred" in info_lines[0]


def test_example_instance_uses_only_expected_inputs():
    with open(EXAMPLE_PATH, 'r', encoding='utf-8') as f:
        example_inputs = yaml.safe_load(f)["use_blueprint"]["input"]
    assert set(example_inputs) - set(EXPECTED_INPUTS) == set()


def test_example_instance_sets_new_inputs_explicitly():
    with open(EXAMPLE_PATH, 'r', encoding='utf-8') as f:
        example_inputs = yaml.safe_load(f)["use_blueprint"]["input"]
    required = {key for key in EXPECTED_INPUTS if key.startswith(tuple(TIERS.values()))}
    required |= {"min_hold_minutes", "pv_power_sensors"}
    assert required - set(example_inputs) == set()
