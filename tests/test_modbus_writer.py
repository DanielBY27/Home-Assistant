import pytest
import yaml
from ha_mock import HomeAssistantMockEnv

def test_modbus_writer_stop_condition_on_tibber_price_spike():
    """Verify that emhass_modbus_writer stop_condition trips when price tier transitions to HIGH_COST."""
    with open('examples/blueprints/emhass_modbuss_writer_pv_battery.yaml', 'r') as f:
        config = yaml.safe_load(f)
        
    stop_template_str = config['use_blueprint']['input']['stop_condition']
    
    # 1. Active charging during cheap tariff (LOW_COST or MODERATE) while status is 'running'
    mock_cheap = {
        "now": "2026-11-14T10:00:00+01:00",
        "states": {
            'input_select.pv_battery_emhass_status': {'state': 'running', 'attributes': {}},
            'sensor.scb_battery_soc': {'state': '20.0', 'attributes': {}},
            'sensor.soc_batt_forecast': {'state': '50.0', 'attributes': {}},
            'sensor.p_batt_forecast': {'state': '0.0', 'attributes': {}},
            'sensor.p_grid_forecast': {'state': '300.0', 'attributes': {}},
            'sensor.p_load_forecast': {'state': '300.0', 'attributes': {}},
            'sensor.energy_price_tier': {
                'state': 'LOW_COST',
                'attributes': {}
            }
        }
    }
    
    env_cheap = HomeAssistantMockEnv(mock_cheap)
    template_cheap = env_cheap.env.from_string(stop_template_str)
    rendered_cheap = template_cheap.render().strip().lower()
    # While price tier is LOW_COST, status is 'running', and SoC < 85, stop_condition should be False
    assert rendered_cheap == 'false', f"Expected false while price is LOW_COST and status is running, got {rendered_cheap}"
    
    # 2. Price tier changes to HIGH_COST during charging
    mock_expensive = {
        "now": "2026-11-14T10:00:00+01:00",
        "states": {
            'input_select.pv_battery_emhass_status': {'state': 'running', 'attributes': {}},
            'sensor.scb_battery_soc': {'state': '25.0', 'attributes': {}},
            'sensor.soc_batt_forecast': {'state': '50.0', 'attributes': {}},
            'sensor.p_batt_forecast': {'state': '0.0', 'attributes': {}},
            'sensor.p_grid_forecast': {'state': '300.0', 'attributes': {}},
            'sensor.p_load_forecast': {'state': '300.0', 'attributes': {}},
            'sensor.energy_price_tier': {
                'state': 'HIGH_COST',
                'attributes': {}
            }
        }
    }
    
    env_expensive = HomeAssistantMockEnv(mock_expensive)
    template_expensive = env_expensive.env.from_string(stop_template_str)
    rendered_expensive = template_expensive.render().strip().lower()
    # Price tier is now HIGH_COST and EMHASS has no active grid plan (p_batt_fc >= -100).
    # stop_condition must evaluate to True, immediately breaking the while loop!
    assert rendered_expensive == 'true', f"Expected true when price tier is HIGH_COST, got {rendered_expensive}"


def test_modbus_writer_resume_when_orphaned_running():
    """Verify start_condition evaluates to True when status is orphaned 'running' after an automation reload."""
    with open('examples/blueprints/emhass_modbuss_writer_pv_battery.yaml', 'r') as f:
        config = yaml.safe_load(f)

    start_template_str = config['use_blueprint']['input']['start_condition']

    # Reproduce today's 12:50 / 12:58 reload scenario:
    # Opportunity grid charging conditions are met, and input_select.pv_battery_emhass_status is stuck at 'running'
    mock_orphaned_running = {
        "now": "2026-11-28T13:00:00+01:00",
        "states": {
            'input_select.pv_battery_emhass_status': {'state': 'running', 'attributes': {}},
            'sensor.scb_battery_soc': {'state': '32.0', 'attributes': {}},
            'sensor.soc_batt_forecast': {
                'state': '65.65',
                'attributes': {
                    'battery_scheduled_soc': [{'soc_batt_forecast': '71.44'}]
                }
            },
            'sensor.p_batt_forecast': {'state': '-1745.15', 'attributes': {}},
            'sensor.p_grid_forecast': {'state': '0.0', 'attributes': {}},
            'sensor.p_load_forecast': {'state': '464.75', 'attributes': {}},
            'sensor.p_pv_forecast': {'state': '3287.0', 'attributes': {}},
            'sensor.scb_dc1_power': {'state': '300.0', 'attributes': {}},
            'sensor.scb_dc2_power': {'state': '365.0', 'attributes': {}},
            'sensor.solcast_pv_forecast_prognose_verbleibende_leistung_heute': {'state': '1.81', 'attributes': {}},
            'sensor.energy_price_tier': {'state': 'MODERATE', 'attributes': {}}
        }
    }

    env = HomeAssistantMockEnv(mock_orphaned_running)
    rendered = env.env.from_string(start_template_str).render().strip().lower()
    assert rendered == 'true', f"Expected start_condition to self-heal and return true when status is 'running', got {rendered}"


def test_modbus_writer_force_mode_start_and_stop():
    """Verify start_condition and stop_condition support 'force' status from the dashboard."""
    with open('examples/blueprints/emhass_modbuss_writer_pv_battery.yaml', 'r') as f:
        config = yaml.safe_load(f)

    start_template_str = config['use_blueprint']['input']['start_condition']
    stop_template_str = config['use_blueprint']['input']['stop_condition']

    # 1. Force mode selected on dashboard with SoC < 85% (even without EMHASS grid plan or PV deficit)
    mock_force_active = {
        "now": "2026-11-28T13:00:00+01:00",
        "states": {
            'input_select.pv_battery_emhass_status': {'state': 'force', 'attributes': {}},
            'sensor.scb_battery_soc': {'state': '50.0', 'attributes': {}},
            'sensor.soc_batt_forecast': {'state': '40.0', 'attributes': {}},
            'sensor.p_batt_forecast': {'state': '200.0', 'attributes': {}},
            'sensor.p_grid_forecast': {'state': '0.0', 'attributes': {}},
            'sensor.p_load_forecast': {'state': '400.0', 'attributes': {}},
            'sensor.p_pv_forecast': {'state': '0.0', 'attributes': {}},
            'sensor.scb_dc1_power': {'state': '0.0', 'attributes': {}},
            'sensor.scb_dc2_power': {'state': '0.0', 'attributes': {}},
            'sensor.solcast_pv_forecast_prognose_verbleibende_leistung_heute': {'state': '15.0', 'attributes': {}},
            'sensor.energy_price_tier': {'state': 'MODERATE', 'attributes': {}}
        }
    }

    env_force = HomeAssistantMockEnv(mock_force_active)
    assert env_force.env.from_string(start_template_str).render().strip().lower() == 'true'
    assert env_force.env.from_string(stop_template_str).render().strip().lower() == 'false'

    # 2. Force mode at 85% allows 3-loop winter recovery start (<= 85) while stop_condition is True; above 85% blocks start
    mock_force_ceiling_85 = {
        **mock_force_active,
        "states": {
            **mock_force_active["states"],
            'sensor.scb_battery_soc': {'state': '85.0', 'attributes': {}}
        }
    }
    env_ceiling_85 = HomeAssistantMockEnv(mock_force_ceiling_85)
    assert env_ceiling_85.env.from_string(start_template_str).render().strip().lower() == 'true'
    assert env_ceiling_85.env.from_string(stop_template_str).render().strip().lower() == 'true'

    mock_force_above_85 = {
        **mock_force_active,
        "states": {
            **mock_force_active["states"],
            'sensor.scb_battery_soc': {'state': '86.0', 'attributes': {}}
        }
    }
    env_above_85 = HomeAssistantMockEnv(mock_force_above_85)
    assert env_above_85.env.from_string(start_template_str).render().strip().lower() == 'false'
    assert env_above_85.env.from_string(stop_template_str).render().strip().lower() == 'true'


def test_modbus_writer_blueprint_cleanup_orphaned_running():
    """Verify blueprint conditions pass when start_condition is false but status is orphaned 'running' so actions can reset it to 'done'."""
    from ha_mock import load_blueprint_and_render_variables, load_example_inputs

    example_inputs = load_example_inputs('examples/blueprints/emhass_modbuss_writer_pv_battery.yaml')
    mock_cleanup = {
        "now": "2026-11-28T16:00:00+01:00",
        "inputs": example_inputs,
        "states": {
            'input_select.pv_battery_emhass_status': {'state': 'running', 'attributes': {}},
            'sensor.scb_battery_soc': {'state': '75.0', 'attributes': {}},
            'sensor.soc_batt_forecast': {'state': '70.0', 'attributes': {}},
            'sensor.p_batt_forecast': {'state': '400.0', 'attributes': {}},
            'sensor.p_grid_forecast': {'state': '0.0', 'attributes': {}},
            'sensor.p_load_forecast': {'state': '400.0', 'attributes': {}},
            'sensor.p_pv_forecast': {'state': '0.0', 'attributes': {}},
            'sensor.scb_dc1_power': {'state': '0.0', 'attributes': {}},
            'sensor.scb_dc2_power': {'state': '0.0', 'attributes': {}},
            'sensor.solcast_pv_forecast_prognose_verbleibende_leistung_heute': {'state': '0.0', 'attributes': {}},
            'sensor.energy_price_tier': {'state': 'HIGH_COST', 'attributes': {}}
        }
    }

    res = load_blueprint_and_render_variables('blueprints/automation/emhass_modbus_writer.yaml', mock_cleanup)
    assert not res.get("actions_blocked_by_condition", False), "Blueprint should allow execution to clean up orphaned 'running' status to 'done'"


def test_modbus_writer_strictly_follows_status_helper():
    """Verify that PV Battery Modbus writer only starts when input_select.pv_battery_emhass_status is 'running' or 'force'."""
    with open('examples/blueprints/emhass_modbuss_writer_pv_battery.yaml', 'r') as f:
        config = yaml.safe_load(f)

    start_template_str = config['use_blueprint']['input']['start_condition']
    stop_template_str = config['use_blueprint']['input']['stop_condition']

    # When Kostal min SoC Controller sets status to 'done', Modbus writer must NOT start even if forecasts are negative
    mock_done = {
        "now": "2026-11-29T11:25:00+01:00",
        "states": {
            'input_select.pv_battery_emhass_status': {'state': 'done', 'attributes': {}},
            'sensor.scb_battery_soc': {'state': '30.0', 'attributes': {}},
            'sensor.energy_price_tier': {'state': 'MODERATE', 'attributes': {}}
        }
    }
    env_done = HomeAssistantMockEnv(mock_done)
    assert env_done.env.from_string(start_template_str).render().strip().lower() == 'false'
    assert env_done.env.from_string(stop_template_str).render().strip().lower() == 'true'


import glob
import json
from ha_mock import load_example_inputs, simulate_modbus_writer_blueprint

MODBUS_SCENARIOS = sorted(glob.glob('tests/scenarios/modbus_writer/*.json'))


@pytest.mark.parametrize("scenario_file", MODBUS_SCENARIOS)
def test_modbus_writer_scenarios(scenario_file):
    """Run data-driven Modbus writer loop scenarios (min_loops, stop_condition, HIGH_COST abort)."""
    with open(scenario_file, 'r', encoding='utf-8') as f:
        scenario = json.load(f)

    mock_data = {
        "now": scenario.get("now", "2026-12-05T03:00:00+01:00"),
        "inputs": load_example_inputs(scenario["example_inputs"]) if "example_inputs" in scenario else {},
        "states": {},
        "iteration_state_changes": scenario.get("iteration_state_changes", {})
    }
    for key, val in scenario.get("overrides", {}).items():
        if key in mock_data["inputs"] or "." not in key:
            mock_data["inputs"][key] = val
        elif isinstance(val, dict):
            mock_data["states"][key] = val
        else:
            mock_data["states"][key] = {"state": str(val), "attributes": {}}

    result = simulate_modbus_writer_blueprint('blueprints/automation/emhass_modbus_writer.yaml', mock_data)
    for k, expected_v in scenario.get("expected", {}).items():
        assert result.get(k) == expected_v, f"[{scenario_file}] {k}: expected {expected_v}, got {result.get(k)} (full={result})"





