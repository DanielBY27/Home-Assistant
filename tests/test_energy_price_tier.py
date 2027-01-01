import ast
import datetime
import re

import jinja2.filters
import pytest
import yaml

from ha_mock import HomeAssistantMockEnv

SENSOR_YAML_PATH = "examples/custom_template_energy_price_tier.yaml"
# The sensor is evaluated at second 5 of the hour
NOW = "2026-12-21T12:00:05+01:00"
HOUR_START = "2026-12-21T12:00:00+01:00"
# Efficiencies 0.944 * 0.944 * 0.965 * 0.965 -> eta_total ~= 0.8298
ETA_TOTAL = 0.944 * 0.944 * 0.965 * 0.965
WEIGHT = 0.02
THRESHOLD = 0.275
# Current price of sensor.unit_load_cost. Deliberately far off: only the forecast slots may count.
MISLEADING_STATE = "0.99"
ENTITY_ID_PATTERN = re.compile(
    r"\b(?:sensor|binary_sensor|number|switch|select|input_[a-z]+)\.[a-z0-9_]+"
)


def _load_block():
    with open(SENSOR_YAML_PATH, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    assert len(data) == 1, "custom_template_energy_price_tier.yaml must only contain the Energy Price Tier block"
    return data[0]


def _load_sensor():
    sensors = _load_block()["sensor"]
    assert len(sensors) == 1
    return sensors[0]


def _as_list(value):
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _triggers(block):
    return _as_list(block.get("triggers", block.get("trigger")))


def _conditions(block):
    return _as_list(block.get("conditions", block.get("condition")))


def _env(states, now):
    env = HomeAssistantMockEnv({"now": now, "states": states}).env
    # Home Assistant keeps the Jinja built-ins for these; the mock replaces them with reduced versions
    for name in ("min", "max", "selectattr"):
        env.filters[name] = jinja2.filters.FILTERS[name]
    return env


def _native(rendered):
    """Home Assistant converts a rendered template into a native type where possible."""
    text = rendered.strip()
    try:
        return ast.literal_eval(text)
    except (ValueError, SyntaxError, TypeError):
        return text


def _slots(start, prices):
    """15-minute forecast entries beginning at `start`, values as strings like EMHASS provides them."""
    begin = datetime.datetime.fromisoformat(start)
    return [
        {
            "date": (begin + datetime.timedelta(minutes=15 * i)).isoformat(),
            "unit_load_cost": None if price is None else str(price),
        }
        for i, price in enumerate(prices)
    ]


def _forecast(hour_prices, later=(), earlier=()):
    """Slots of the previous (11:00), the current (12:00) and the next (13:00) hour."""
    return (
        _slots("2026-12-21T11:00:00+01:00", earlier)
        + _slots(HOUR_START, hour_prices)
        + _slots("2026-12-21T13:00:00+01:00", later)
    )


class _Evaluation:
    """One evaluation of the block: `variables` rendered in order, then any sensor template."""

    def __init__(self, forecast, now=NOW, state=MISLEADING_STATE):
        attrs = {} if forecast is None else {"unit_load_cost_forecasts": forecast}
        self.env = _env({"sensor.unit_load_cost": {"state": state, "attributes": attrs}}, now)
        self.variables = {}
        for name, value in _load_block()["variables"].items():
            if isinstance(value, str):
                value = _native(self.env.from_string(value).render(**self.variables))
            self.variables[name] = value

    def render(self, key):
        sensor = _load_sensor()
        assert key in sensor or key in sensor["attributes"], f"sensor has no '{key}'"
        template = sensor[key] if key in sensor else sensor["attributes"][key]
        return self.env.from_string(str(template)).render(**self.variables).strip()

    def number(self, key):
        return float(self.render(key))


def _break_even(min_price):
    return min_price / ETA_TOTAL + WEIGHT


def _condition_result(now, hour_start):
    """Render the block condition without block variables, as Home Assistant does."""
    conditions = _conditions(_load_block())
    assert len(conditions) == 1, "exactly one block condition expected"
    condition = conditions[0]
    if isinstance(condition, dict):
        assert condition["condition"] == "template"
        condition = condition["value_template"]
    attrs = {} if hour_start is None else {"hour_start": hour_start}
    states = {"sensor.energy_price_tier": {"state": "MODERATE", "attributes": attrs}}
    return _env(states, now).from_string(condition).render().strip().lower() == "true"


def _strings(node):
    if isinstance(node, dict):
        for value in node.values():
            yield from _strings(value)
    elif isinstance(node, list):
        for value in node:
            yield from _strings(value)
    elif isinstance(node, str):
        yield node


def test_file_contains_only_the_energy_price_tier_sensor():
    sensor = _load_sensor()
    assert sensor["unique_id"] == "energy_price_tier"
    assert sensor["name"] == "Energy Price Tier"


def test_attribute_names():
    assert set(_load_sensor()["attributes"]) == {
        "current_price_ct",
        "min_forecast_price_ct",
        "break_even_price_ct",
        "distance_to_break_even_ct",
        "total_efficiency_pct",
        "weight_battery_discharge",
        "low_cost_threshold_eur",
        "hour_start",
        "reason",
    }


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
    assert variables["low_cost_threshold_eur"] == THRESHOLD
    # No hard-coded efficiency literals in the sensor templates
    sensor_part = "".join(_strings(_load_sensor()))
    assert "0.944" not in sensor_part and "0.965" not in sensor_part


def test_triggers_are_every_five_minutes_at_second_five_and_template_reload():
    triggers = {}
    raw = _triggers(_load_block())
    assert len(raw) == 2, "exactly the time_pattern and the template reload trigger expected"
    for entry in raw:
        trigger = dict(entry)
        kind = trigger.pop("trigger", trigger.pop("platform", None))
        trigger.pop("id", None)
        triggers[kind] = trigger
    assert triggers == {
        "time_pattern": {"minutes": "/5", "seconds": 5},
        "event": {"event_type": "event_template_reloaded"},
    }


@pytest.mark.parametrize("minute", ["00", "35", "55"])
@pytest.mark.parametrize(
    "stored_hour_start, expected",
    [
        (None, True),  # no result yet
        ("2026-12-21T11:00:00+01:00", True),  # previous hour (also restored after a restart)
        ("2026-12-20T12:00:00+01:00", True),  # same clock hour, previous day
        (HOUR_START, False),
    ],
)
def test_condition_is_true_only_without_a_result_for_the_current_hour(minute, stored_hour_start, expected):
    assert _condition_result(f"2026-12-21T12:{minute}:05+01:00", stored_hour_start) is expected


def test_condition_is_false_after_the_sensor_stored_its_own_hour_start():
    result = _Evaluation(_forecast([0.30] * 4))
    stored = _native(result.render("hour_start"))
    assert _condition_result("2026-12-21T12:05:05+01:00", stored) is False
    assert _condition_result("2026-12-21T13:00:05+01:00", stored) is True


@pytest.mark.parametrize("now", [NOW, "2026-12-21T12:35:05+01:00"])
def test_hour_start_is_the_start_of_the_evaluated_hour(now):
    rendered = _Evaluation(_forecast([0.30] * 4), now=now).render("hour_start")
    assert datetime.datetime.fromisoformat(rendered) == datetime.datetime.fromisoformat(HOUR_START)


def test_only_the_unit_load_cost_sensor_and_in_the_condition_the_own_sensor_are_referenced():
    block = _load_block()
    condition_key = "conditions" if "conditions" in block else "condition"
    assert condition_key in block, "block condition is missing"
    in_condition = set()
    for text in _strings(block.pop(condition_key)):
        in_condition.update(ENTITY_ID_PATTERN.findall(text))
    elsewhere = set()
    for text in _strings(block):
        elsewhere.update(ENTITY_ID_PATTERN.findall(text))
    assert in_condition == {"sensor.energy_price_tier"}
    assert elsewhere == {"sensor.unit_load_cost"}


@pytest.mark.parametrize("price, expected", [(0.274, "LOW_COST"), (0.276, "MODERATE")])
def test_hour_price_around_the_low_cost_threshold(price, expected):
    # Break-even stays above both prices
    assert _Evaluation(_forecast([price] * 4, later=[0.34])).render("state") == expected


def test_price_above_break_even_is_high_cost():
    price = round(_break_even(0.34) + 0.01, 4)  # ~0.43
    assert _Evaluation(_forecast([price] * 4, later=[0.34, 0.40, 0.44])).render("state") == "HIGH_COST"


def test_price_between_low_threshold_and_break_even_is_moderate():
    assert _Evaluation(_forecast([0.38] * 4, later=[0.34, 0.40, 0.44])).render("state") == "MODERATE"


@pytest.mark.parametrize("price", [0.26, 0.27, 0.274])
def test_price_below_low_cost_threshold_is_low_cost(price):
    assert _Evaluation(_forecast([price] * 4, later=[0.25, 0.40, 0.44])).render("state") == "LOW_COST"


def test_low_cost_wins_over_break_even_when_forecast_minimum_is_very_low():
    # Break-even ~0.08 is below the threshold: a price of 0.27 must still allow grid charging
    assert _Evaluation(_forecast([0.27] * 4, later=[0.05, 0.10])).render("state") == "LOW_COST"
    assert _Evaluation(_forecast([0.28] * 4, later=[0.05, 0.10])).render("state") == "HIGH_COST"


def test_mean_of_the_slots_decides_not_a_single_slot():
    result = _Evaluation(_forecast([0.26, 0.28, 0.27, 0.28]))
    assert result.render("state") == "LOW_COST"
    assert result.number("current_price_ct") == pytest.approx(27.25, abs=0.01)


def test_slots_of_other_hours_do_not_influence_the_hour_price():
    result = _Evaluation(_forecast([0.30] * 4, later=[0.90] * 4, earlier=[0.90] * 4))
    assert result.render("state") == "MODERATE"
    assert result.number("current_price_ct") == pytest.approx(30.0, abs=0.01)


def test_slot_dates_are_compared_as_datetimes_not_as_text():
    # Same instants written in UTC: 11:00+00:00 is 12:00 local time, 12:00+00:00 is the next hour
    forecast = _slots("2026-12-21T11:00:00+00:00", [0.30] * 4) + _slots("2026-12-21T12:00:00+00:00", [0.90] * 4)
    assert _Evaluation(forecast).number("current_price_ct") == pytest.approx(30.0, abs=0.01)


def test_late_start_uses_the_remaining_slots_of_the_hour():
    forecast = _slots("2026-12-21T12:30:00+01:00", [0.25, 0.29]) + _slots("2026-12-21T13:00:00+01:00", [0.50] * 4)
    result = _Evaluation(forecast, now="2026-12-21T12:35:05+01:00")
    assert result.render("availability") == "True"
    assert result.render("state") == "LOW_COST"
    assert result.number("current_price_ct") == pytest.approx(27.0, abs=0.01)


@pytest.mark.parametrize("invalid", ["not-a-number", None])
def test_non_numeric_slot_in_the_hour_is_ignored(invalid):
    result = _Evaluation(_forecast([0.30, invalid, 0.32, 0.31]))
    assert result.render("availability") == "True"
    assert result.number("current_price_ct") == pytest.approx(31.0, abs=0.01)


def test_string_prices_and_invalid_entries_in_forecast_are_handled():
    result = _Evaluation(_forecast([0.34, "not-a-number", None, 0.44]))
    assert result.render("state") == "MODERATE"  # mean 0.39, break-even ~0.43
    assert result.number("min_forecast_price_ct") == pytest.approx(34.0, abs=0.01)


def test_availability_requires_a_numeric_price_in_the_current_hour():
    def avail(forecast):
        return _Evaluation(forecast).render("availability")

    assert avail(_forecast([0.30, 0.40])) == "True"
    assert avail([]) == "False"
    assert avail(None) == "False"
    assert avail(_forecast([None, "x"])) == "False"
    assert avail(_forecast([None, "x"], later=[0.30] * 4)) == "False"
    assert avail(_forecast([], later=[0.30] * 4)) == "False"
    assert avail(_forecast([], earlier=[0.30] * 4)) == "False"


def test_availability_does_not_depend_on_the_current_price_state():
    assert _Evaluation(_forecast([0.30] * 4), state="unavailable").render("availability") == "True"


def test_attributes_are_consistent_with_state_logic():
    # Hour price 0.38, forecast minimum 0.34 in the next hour
    result = _Evaluation(_forecast([0.37, 0.39, 0.37, 0.39], later=[0.34, 0.40, 0.44]))
    assert result.number("break_even_price_ct") == pytest.approx(_break_even(0.34) * 100, abs=0.01)
    assert result.number("distance_to_break_even_ct") == pytest.approx(
        (0.38 - _break_even(0.34)) * 100, abs=0.01
    )
    assert result.number("min_forecast_price_ct") == pytest.approx(34.0, abs=0.01)
    assert result.number("current_price_ct") == pytest.approx(38.0, abs=0.01)
    assert result.number("total_efficiency_pct") == pytest.approx(ETA_TOTAL * 100, abs=0.1)
    assert result.number("weight_battery_discharge") == pytest.approx(WEIGHT)
    assert result.number("low_cost_threshold_eur") == pytest.approx(THRESHOLD)


@pytest.mark.parametrize(
    "price, expected",
    [
        (0.2734, "LOW_COST: 27.34 ct < 27.50 ct (fixed limit)"),
        (0.3311, "HIGH_COST: 33.11 ct > 30.31 ct (23.49 ct / 0.83 + 2.00 ct)"),
        (0.2988, "MODERATE: 27.50 ct <= 29.88 ct <= 30.31 ct (fixed limit to break-even)"),
        # The comparison uses unrounded values, only the printed prices are rounded
        (0.274999, "LOW_COST: 27.50 ct < 27.50 ct (fixed limit)"),
    ],
)
def test_reason_explains_the_tier(price, expected):
    result = _Evaluation(_forecast([price] * 4, later=[0.2349]))
    assert result.render("reason") == expected
    assert result.render("state") == expected.split(":")[0]


# Real prices of 2026-12-30, forecast minimum 0.2349, break-even 0.3031
REAL_SERIES = {
    20: [0.3298, 0.3242, 0.3097, 0.3030],
    21: [0.3175, 0.3101, 0.2939, 0.2864],
    22: [0.3210, 0.3033, 0.2972, 0.2737],
    23: [0.2915, 0.2734, 0.2711, 0.2578],
}


@pytest.mark.parametrize(
    "hour, mean, expected",
    [
        (20, 0.3167, "HIGH_COST"),
        (21, 0.3020, "MODERATE"),
        (22, 0.2988, "MODERATE"),
        (23, 0.2734, "LOW_COST"),
    ],
)
def test_real_price_series(hour, mean, expected):
    forecast = []
    for slot_hour, prices in REAL_SERIES.items():
        if slot_hour >= hour:  # past slots are no longer in the forecast
            forecast += _slots(f"2026-12-30T{slot_hour}:00:00+01:00", prices)
    forecast += _slots("2026-12-31T03:00:00+01:00", [0.2349])
    result = _Evaluation(forecast, now=f"2026-12-30T{hour}:00:05+01:00")
    assert result.render("state") == expected
    assert result.number("current_price_ct") == pytest.approx(mean * 100, abs=0.01)
    assert result.number("break_even_price_ct") == pytest.approx(30.31, abs=0.01)


@pytest.mark.parametrize(
    "key", ["min_forecast_price_ct", "break_even_price_ct", "distance_to_break_even_ct"]
)
def test_price_attributes_without_forecast_render_none(key):
    assert _Evaluation([]).render(key) in ("None", "none")
    assert _Evaluation(None).render(key) in ("None", "none")
