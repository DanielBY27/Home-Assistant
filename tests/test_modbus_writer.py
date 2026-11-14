import pytest
import yaml
from ha_mock import HomeAssistantMockEnv

def test_modbus_writer_stop_condition_on_tibber_price_spike():
    """Verify that emhass_modbus_writer stop_condition trips when price tier transitions to HIGH_COST."""
    with open('examples/blueprints/emhass_modbuss_writer_pv_battery.yaml', 'r') as f:
        config = yaml.safe_load(f)
        
    stop_template_str = config['use_blueprint']['input']['stop_condition']
    
    # 1. Active charging during cheap tariff (LOW_COST or MODERATE)
    mock_cheap = {
        "now": "2026-11-14T10:00:00+01:00",
        "states": {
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
    # While price tier is LOW_COST and target not reached (20 < 50), stop_condition should be False
    assert rendered_cheap == 'false', f"Expected false while price is LOW_COST, got {rendered_cheap}"
    
    # 2. Price tier changes to HIGH_COST during charging
    mock_expensive = {
        "now": "2026-11-14T10:00:00+01:00",
        "states": {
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


