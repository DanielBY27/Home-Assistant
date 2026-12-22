import pytest
import yaml

from ha_mock import HomeAssistantMockEnv

SENSOR_YAML_PATH = "examples/custom_template_energy_price_tier.yaml"
NOW = "2026-12-21T12:00:00+01:00"
# Efficiencies 0.944 * 0.944 * 0.965 * 0.965 -> eta_total ~= 0.8298
ETA_TOTAL = 0.944 * 0.944 * 0.965 * 0.965
WEIGHT = 0.02


def _load_block():
    with open(SENSOR_YAML_PATH, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    assert len(data) == 1, "custom_template_energy_price_tier.yaml must only contain the Energy Price Tier block"
    return data[0]


def _load_sensor():
    sensors = _load_block()["sensor"]
    assert len(sensors) == 1
    return sensors[0]


def _env(current_price, forecast_prices):
    if forecast_prices is None:
        attrs = {}
    else:
        attrs = {"unit_load_cost_forecasts": [{"unit_load_cost": p} for p in forecast_prices]}
    states = {"sensor.unit_load_cost": {"state": str(current_price), "attributes": attrs}}
    return HomeAssistantMockEnv({"now": NOW, "states": states}).env


def _render(key, current_price, forecast_prices):
    sensor = _load_sensor()
    template = sensor[key] if key in sensor else sensor["attributes"][key]
    variables = _load_block()["variables"]
    return _env(current_price, forecast_prices).from_string(template).render(**variables).strip()


def _break_even(min_price):
    return min_price / ETA_TOTAL + WEIGHT


def test_file_contains_only_the_energy_price_tier_sensor():
    sensor = _load_sensor()
    assert sensor["unique_id"] == "energy_price_tier"
    assert sensor["name"] == "Energy Price Tier"


def test_no_enum_options_in_yaml_sensor():
    # `options` / device_class enum are not valid for YAML template sensors (HA rejected the file on 2026-12-22)
    sensor = _load_sensor()
    assert "options" not in sensor
    assert sensor.get("device_class") != "enum"
    assert "unit_of_measurement" not in sensor


def test_constants_are_defined_once_in_variables():
    variables = _load_block()["variables"]
    assert variables["battery_charge_efficiency"] == 0.944
    assert variables["battery_discharge_efficiency"] == 0.944
    assert variables["inverter_efficiency_ac_dc"] == 0.965
    assert variables["inverter_efficiency_dc_ac"] == 0.965
    assert variables["weight_battery_discharge"] == 0.02
    assert variables["low_cost_threshold_eur"] == 0.30
    # No hard-coded efficiency literals in the sensor templates
    with open(SENSOR_YAML_PATH, "r", encoding="utf-8") as f:
        raw = f.read()
    sensor_part = raw.split("  sensor:\n", 1)[1]
    assert "0.944" not in sensor_part and "0.965" not in sensor_part


def test_price_above_break_even_is_high_cost():
    forecast = [0.34, 0.40, 0.44]
    price = round(_break_even(0.34) + 0.01, 4)  # ~0.43
    assert _render("state", price, forecast) == "HIGH_COST"


def test_price_between_low_threshold_and_break_even_is_moderate():
    assert _render("state", 0.38, [0.34, 0.40, 0.44]) == "MODERATE"


@pytest.mark.parametrize("price", [0.26, 0.28, 0.29])
def test_price_below_low_cost_threshold_is_low_cost(price):
    assert _render("state", price, [0.25, 0.40, 0.44]) == "LOW_COST"


def test_low_cost_wins_over_break_even_when_forecast_minimum_is_very_low():
    # Break-even ~0.14 is below the threshold: a price of 0.28 must still allow grid charging
    assert _render("state", 0.28, [0.05, 0.10]) == "LOW_COST"
    assert _render("state", 0.33, [0.05, 0.10]) == "HIGH_COST"


def test_string_prices_and_invalid_entries_in_forecast_are_handled():
    forecast = ["0.34", "not-a-number", None, 0.44]
    assert _render("state", 0.38, forecast) == "MODERATE"
    assert float(_render("min_forecast_price_ct", 0.38, forecast)) == pytest.approx(34.0, abs=0.01)


def test_availability_requires_numeric_price_and_forecast():
    template = _load_sensor()["availability"]
    variables = _load_block()["variables"]

    def avail(price, forecast):
        return _env(price, forecast).from_string(template).render(**variables).strip()

    assert avail(0.35, [0.30, 0.40]) == "True"
    assert avail(0.35, []) == "False"  # empty forecast list must not raise in the state template
    assert avail(0.35, None) == "False"
    assert avail(0.35, [None, "x"]) == "False"
    assert avail("unavailable", [0.30, 0.40]) == "False"


def test_attributes_are_consistent_with_state_logic():
    forecast = [0.34, 0.40, 0.44]
    price = 0.38
    assert float(_render("break_even_price_ct", price, forecast)) == pytest.approx(
        _break_even(0.34) * 100, abs=0.01
    )
    assert float(_render("distance_to_break_even_ct", price, forecast)) == pytest.approx(
        (price - _break_even(0.34)) * 100, abs=0.01
    )
    assert float(_render("min_forecast_price_ct", price, forecast)) == pytest.approx(34.0, abs=0.01)
    assert float(_render("current_price_ct", price, forecast)) == pytest.approx(38.0, abs=0.01)
    assert float(_render("total_efficiency_pct", price, forecast)) == pytest.approx(
        ETA_TOTAL * 100, abs=0.1
    )
    assert float(_render("weight_battery_discharge", price, forecast)) == pytest.approx(0.02)
    assert float(_render("low_cost_threshold_eur", price, forecast)) == pytest.approx(0.30)


@pytest.mark.parametrize(
    "key", ["min_forecast_price_ct", "break_even_price_ct", "distance_to_break_even_ct"]
)
def test_price_attributes_without_forecast_render_none(key):
    assert _render(key, 0.38, []) in ("None", "none")
    assert _render(key, 0.38, None) in ("None", "none")
