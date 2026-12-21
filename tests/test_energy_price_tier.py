import datetime
from zoneinfo import ZoneInfo

import pytest
import yaml

from ha_mock import HomeAssistantMockEnv

SENSOR_YAML_PATH = "examples/sensors/energy_price_tier.yaml"
TZ_BERLIN = ZoneInfo("Europe/Berlin")
DAY_START = "2026-12-21T00:00:00+01:00"

# Tibber prices of 2026-12-21 (EUR/kWh, rounded to 0.1 ct, 96 x 15 min).
# Spread only 9.5 ct, daily average 0.3882. The 2026-12-20 sensor (minimum spread 0.10)
# stayed HIGH_COST all day and blocked the planned EMHASS night charge (SoC 65 -> 11 %).
PRICES_2026_12_21_CT = [
    35.8, 35.0, 35.2, 34.5, 35.4, 34.8, 34.6, 34.6, 34.5, 34.5, 34.5, 34.8,  # 00:00-02:45
    34.6, 34.6, 34.4, 34.2, 34.5, 34.3, 34.2, 34.7, 34.4, 34.6, 35.3, 36.9,  # 03:00-05:45
    35.6, 37.4, 38.5, 39.5, 38.6, 39.5, 40.8, 41.4, 41.5, 41.4, 41.3, 41.2,  # 06:00-08:45
    42.0, 41.5, 40.9, 40.5, 41.5, 41.2, 40.7, 40.8, 41.0, 40.8, 40.4, 40.4,  # 09:00-11:45
    40.4, 39.9, 40.1, 40.0, 41.6, 41.9, 42.3, 41.8, 41.8, 41.8, 42.1, 42.7,  # 12:00-14:45
    41.5, 42.3, 42.7, 43.0, 41.9, 42.3, 42.1, 42.6, 42.2, 41.7, 42.2, 42.8,  # 15:00-17:45
    43.0, 42.2, 41.9, 41.3, 42.1, 42.0, 41.6, 40.8, 40.9, 39.4, 38.8, 38.1,  # 18:00-20:45
    38.8, 38.0, 36.3, 35.1, 37.1, 36.1, 35.1, 34.3, 35.5, 34.7, 34.0, 33.5,  # 21:00-23:45
]


def _load_sensor_state_template():
    with open(SENSOR_YAML_PATH, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return data[0]["sensor"][0]["state"]


def _generate_slots(start_iso, count, price_fn):
    """Generate 15-minute Tibber cache slots starting at start_iso."""
    start_dt = datetime.datetime.fromisoformat(start_iso)
    slots = []
    for idx in range(count):
        slot_dt = start_dt + datetime.timedelta(minutes=15 * idx)
        slots.append(
            {
                "start_time": slot_dt.isoformat(),
                "price": round(float(price_fn(slot_dt, idx)), 4),
            }
        )
    return slots


def _real_day_slots():
    return _generate_slots(DAY_START, 96, lambda _, idx: PRICES_2026_12_21_CT[idx] / 100)


def _flat_day_slots(price, count=96):
    return _generate_slots(DAY_START, count, lambda *_: price)


def _emhass_plan(start_iso, values, key):
    """EMHASS forecast attribute list (15-min slots, values as strings like the real sensor)."""
    start_dt = datetime.datetime.fromisoformat(start_iso)
    return [
        {
            "date": (start_dt + datetime.timedelta(minutes=15 * idx)).isoformat(),
            key: f"{float(value):.2f}",
        }
        for idx, value in enumerate(values)
    ]


def _render_tier(
    now_iso,
    tibber_state,
    price_data,
    tibber_attrs=None,
    batt_plan=None,
    pv_plan=None,
    emhass_state="0.00",
):
    """Render the tier template.

    batt_plan / pv_plan: lists of watts starting at the slot that contains now_iso.
    None means no EMHASS plan (attribute missing).
    """
    now_dt = datetime.datetime.fromisoformat(now_iso)
    slot_start = now_dt.replace(minute=(now_dt.minute // 15) * 15, second=0, microsecond=0)
    states = {
        "sensor.tibber27a_strompreis": {
            "state": tibber_state,
            "attributes": tibber_attrs or {},
        },
        "sensor.tibber_rohdaten_cache": {
            "state": "ok",
            "attributes": {"price_data": price_data},
        },
    }
    if batt_plan is not None:
        states["sensor.p_batt_forecast"] = {
            "state": emhass_state,
            "attributes": {
                "battery_scheduled_power": _emhass_plan(
                    slot_start.isoformat(), batt_plan, "p_batt_forecast"
                )
            },
        }
    if pv_plan is not None or batt_plan is not None:
        pv_values = pv_plan if pv_plan is not None else [0.0] * len(batt_plan)
        states["sensor.p_pv_forecast"] = {
            "state": emhass_state,
            "attributes": {
                "forecasts": _emhass_plan(slot_start.isoformat(), pv_values, "p_pv_forecast")
            },
        }
    env = HomeAssistantMockEnv({"now": now_iso, "states": states}).env
    return env.from_string(_load_sensor_state_template()).render().strip()


def _price_at(now_iso):
    now_dt = datetime.datetime.fromisoformat(now_iso)
    idx = (now_dt.hour * 60 + now_dt.minute) // 15
    return f"{PRICES_2026_12_21_CT[idx] / 100:.4f}"


# --- Mock sanity -----------------------------------------------------------------


def test_ha_mock_is_number_global_and_filter():
    env = HomeAssistantMockEnv({"now": "2026-12-03T12:00:00+01:00", "states": {}}).env
    assert env.from_string("{{ is_number('0.42') }}").render() == "True"
    assert env.from_string("{{ '0.42' | is_number }}").render() == "True"
    assert env.from_string("{{ is_number(-0.05) }}").render() == "True"
    assert env.from_string("{{ is_number('unavailable') }}").render() == "False"
    assert env.from_string("{{ is_number('unknown') }}").render() == "False"
    assert env.from_string("{{ is_number(none) }}").render() == "False"
    assert env.from_string("{{ is_number(true) }}").render() == "False"
    assert env.from_string("{{ is_number('nan') }}").render() == "False"


# --- Hard rules ------------------------------------------------------------------


@pytest.mark.parametrize("price", ["0.25", "0.30", "-0.02"])
def test_price_at_or_below_fixed_threshold_is_low_cost(price):
    slots = _flat_day_slots(float(price))
    assert _render_tier("2026-12-21T02:00:00+01:00", price, slots) == "LOW_COST"


def test_price_above_max_limit_is_high_cost_even_with_planned_charge():
    slots = _flat_day_slots(0.61)
    tier = _render_tier("2026-12-21T02:00:00+01:00", "0.61", slots, batt_plan=[-9000, -9000])
    assert tier == "HIGH_COST"


@pytest.mark.parametrize("invalid_state", ["unavailable", "unknown", "", "not_a_number"])
def test_invalid_tibber_price_returns_high_cost(invalid_state):
    slots = _flat_day_slots(0.25)
    tier = _render_tier(
        "2026-12-21T02:00:00+01:00", invalid_state, slots, batt_plan=[-9000, -9000]
    )
    assert tier == "HIGH_COST"


# --- EMHASS plan rules -----------------------------------------------------------


def test_regression_2026_12_21_planned_night_charge_is_moderate():
    # 04:25: EMHASS planned -8400 W grid charge at 34.3 ct, PV 0. The old sensor said HIGH_COST.
    now_iso = "2026-12-21T04:25:00+01:00"
    tier = _render_tier(
        now_iso, _price_at(now_iso), _real_day_slots(), batt_plan=[-8400.44, 0, 0]
    )
    assert tier == "MODERATE"


def test_planned_grid_charge_above_average_is_moderate():
    # 18:00 (43 ct, well above average + 3 %): only the EMHASS charge can make it MODERATE
    now_iso = "2026-12-21T18:00:00+01:00"
    slots = _real_day_slots()
    assert _render_tier(now_iso, _price_at(now_iso), slots, batt_plan=[0, 0, 0]) == "HIGH_COST"
    assert (
        _render_tier(now_iso, _price_at(now_iso), slots, batt_plan=[-9500, 0, 0]) == "MODERATE"
    )


def test_plan_gap_of_one_slot_is_bridged():
    now_iso = "2026-12-21T18:00:00+01:00"
    slots = _real_day_slots()
    # Current slot pauses, next slot charges -> stay MODERATE (22:45 / 23:00 / 23:15 pattern)
    assert (
        _render_tier(now_iso, _price_at(now_iso), slots, batt_plan=[0, -9294, 0]) == "MODERATE"
    )
    # Charge only two slots ahead -> not yet
    assert (
        _render_tier(now_iso, _price_at(now_iso), slots, batt_plan=[0, 0, -9500]) == "HIGH_COST"
    )


def test_plan_slot_matching_uses_timestamps_not_list_position():
    # The plan list still contains the previous slot (17:45, charging) -> must be ignored
    now_iso = "2026-12-21T18:05:00+01:00"
    slots = _real_day_slots()
    states_plan = _emhass_plan("2026-12-21T17:45:00+01:00", [-9500, 0, 0, 0], "p_batt_forecast")
    pv_plan = _emhass_plan("2026-12-21T17:45:00+01:00", [0, 0, 0, 0], "p_pv_forecast")
    env = HomeAssistantMockEnv(
        {
            "now": now_iso,
            "states": {
                "sensor.tibber27a_strompreis": {"state": "0.4300", "attributes": {}},
                "sensor.tibber_rohdaten_cache": {
                    "state": "ok",
                    "attributes": {"price_data": slots},
                },
                "sensor.p_batt_forecast": {
                    "state": "0.00",
                    "attributes": {"battery_scheduled_power": states_plan},
                },
                "sensor.p_pv_forecast": {"state": "0.00", "attributes": {"forecasts": pv_plan}},
            },
        }
    ).env
    assert env.from_string(_load_sensor_state_template()).render().strip() == "HIGH_COST"


def test_charge_covered_by_pv_is_not_a_grid_charge():
    now_iso = "2026-12-21T13:00:00+01:00"
    slots = _real_day_slots()
    tier = _render_tier(
        now_iso, _price_at(now_iso), slots, batt_plan=[-2000, -2000], pv_plan=[2500, 2500]
    )
    assert tier == "HIGH_COST"
    # PV covers only part of it: 4000 W charge - 2500 W PV = 1500 W from the grid
    tier = _render_tier(
        now_iso, _price_at(now_iso), slots, batt_plan=[-4000, 0], pv_plan=[2500, 2500]
    )
    assert tier == "MODERATE"


def test_planned_discharge_is_high_cost_even_below_average():
    # 03:00 (34.6 ct) is below average -> hold case would be MODERATE, discharge plan wins
    now_iso = "2026-12-21T03:00:00+01:00"
    slots = _real_day_slots()
    assert _render_tier(now_iso, _price_at(now_iso), slots, batt_plan=[0, 0]) == "MODERATE"
    assert _render_tier(now_iso, _price_at(now_iso), slots, batt_plan=[1500, 0]) == "HIGH_COST"
    # Small discharge below the 500 W threshold is treated as hold
    assert _render_tier(now_iso, _price_at(now_iso), slots, batt_plan=[300, 0]) == "MODERATE"


@pytest.mark.parametrize("emhass_state", ["unavailable", "unknown"])
def test_emhass_unavailable_falls_back_to_price_rules(emhass_state):
    now_iso = "2026-12-21T18:00:00+01:00"
    slots = _real_day_slots()
    tier = _render_tier(
        now_iso, _price_at(now_iso), slots, batt_plan=[-9500, -9500], emhass_state=emhass_state
    )
    assert tier == "HIGH_COST"
    now_iso = "2026-12-21T03:00:00+01:00"
    tier = _render_tier(
        now_iso, _price_at(now_iso), slots, batt_plan=[1500, 0], emhass_state=emhass_state
    )
    assert tier == "MODERATE"


# --- Hold case: daily average ----------------------------------------------------


def test_hold_case_compares_smoothed_price_with_daily_average():
    # Daily average 0.40 -> limit 0.412
    slots = _generate_slots(DAY_START, 96, lambda _, idx: 0.41 if idx < 48 else 0.39)
    assert _render_tier("2026-12-21T06:00:00+01:00", "0.4100", slots) == "MODERATE"
    slots_high = _generate_slots(DAY_START, 96, lambda _, idx: 0.42 if idx < 48 else 0.38)
    assert _render_tier("2026-12-21T06:00:00+01:00", "0.4200", slots_high) == "HIGH_COST"


def test_tomorrow_prices_do_not_change_the_daily_average():
    # 13:03 the cache gains tomorrow's 96 slots. An expensive tomorrow must not shift today's tier.
    today_only = _real_day_slots()
    expensive_tomorrow = today_only + _generate_slots(
        "2026-12-22T00:00:00+01:00", 96, lambda *_: 0.80
    )
    cheap_tomorrow = today_only + _generate_slots(
        "2026-12-22T00:00:00+01:00", 96, lambda *_: 0.20
    )
    for hour in range(13, 24):
        now_iso = f"2026-12-21T{hour:02d}:00:00+01:00"
        price = _price_at(now_iso)
        base = _render_tier(now_iso, price, today_only)
        assert _render_tier(now_iso, price, expensive_tomorrow) == base
        assert _render_tier(now_iso, price, cheap_tomorrow) == base


def test_real_day_without_plan_has_at_most_two_tier_changes():
    # Replay 2026-12-21 slot by slot (no EMHASS plan): night MODERATE, day HIGH_COST, evening MODERATE
    slots = _real_day_slots()
    tiers = []
    for idx in range(96):
        slot_dt = datetime.datetime.fromisoformat(DAY_START) + datetime.timedelta(minutes=15 * idx)
        now_iso = (slot_dt + datetime.timedelta(minutes=1)).isoformat()
        tiers.append(_render_tier(now_iso, _price_at(now_iso), slots))
    changes = [idx for idx in range(1, 96) if tiers[idx] != tiers[idx - 1]]
    assert len(changes) <= 2, list(zip(changes, [tiers[i] for i in changes]))
    assert tiers[0] == "MODERATE"
    assert tiers[48] == "HIGH_COST"  # 12:00
    assert tiers[95] == "MODERATE"  # 23:45


# --- Smoothing (+-2 slots) -------------------------------------------------------


def test_single_cheap_slot_between_expensive_slots_is_not_low_cost():
    slots = _generate_slots(DAY_START, 96, lambda _, idx: 0.29 if idx == 40 else 0.31)
    assert _render_tier("2026-12-21T10:00:00+01:00", "0.2900", slots) != "LOW_COST"


def test_single_expensive_slot_between_cheap_slots_stays_low_cost():
    slots = _generate_slots(DAY_START, 96, lambda _, idx: 0.31 if idx == 40 else 0.29)
    assert _render_tier("2026-12-21T10:00:00+01:00", "0.3100", slots) == "LOW_COST"


def test_window_is_truncated_at_day_edges():
    # Cache holds only today: 00:00 has no past slots, 23:45 has no future slots
    slots = _generate_slots(DAY_START, 96, lambda _, idx: 0.25 if idx in (0, 95) else 0.45)
    # 00:00 window = 0.25, 0.45, 0.45 -> mean 0.3833 > 0.30, average ~0.446 -> MODERATE
    assert _render_tier("2026-12-21T00:01:00+01:00", "0.2500", slots) == "MODERATE"
    assert _render_tier("2026-12-21T23:50:00+01:00", "0.2500", slots) == "MODERATE"


# --- Cache fallbacks ---------------------------------------------------------------


def test_stale_cache_uses_current_price_and_tibber_average():
    # get_prices failed: the cache still holds only yesterday
    stale = _generate_slots("2026-12-20T00:00:00+01:00", 96, lambda *_: 0.20)
    attrs = {"avg_price": 0.40}
    assert _render_tier("2026-12-21T10:00:00+01:00", "0.4100", stale, attrs) == "MODERATE"
    assert _render_tier("2026-12-21T10:00:00+01:00", "0.4500", stale, attrs) == "HIGH_COST"
    assert _render_tier("2026-12-21T10:00:00+01:00", "0.2900", stale, attrs) == "LOW_COST"


def test_empty_cache_without_average_disables_hold_rule():
    assert _render_tier("2026-12-21T10:00:00+01:00", "0.3500", []) == "HIGH_COST"
    assert _render_tier("2026-12-21T10:00:00+01:00", "0.2900", []) == "LOW_COST"
    # EMHASS charge still works without any cache
    assert (
        _render_tier("2026-12-21T10:00:00+01:00", "0.3500", [], batt_plan=[-9000, 0])
        == "MODERATE"
    )


def test_malformed_entries_do_not_raise():
    valid_slots = _flat_day_slots(0.40)
    corrupted_slots = [
        "not-a-mapping",
        {"start_time": None, "price": 0.10},
        {"start_time": "not-a-timestamp", "price": 0.10},
        {"price": 0.10},
        {"start_time": "2026-12-21T10:00:00+01:00", "price": "invalid"},
        {"start_time": "2026-12-21T10:15:00+01:00", "price": None},
    ] + valid_slots
    states = {
        "sensor.tibber27a_strompreis": {"state": "0.4000", "attributes": {}},
        "sensor.tibber_rohdaten_cache": {
            "state": "ok",
            "attributes": {"price_data": corrupted_slots},
        },
        "sensor.p_batt_forecast": {
            "state": "0.00",
            "attributes": {
                "battery_scheduled_power": [
                    "x",
                    {"date": None, "p_batt_forecast": "-9000"},
                    {"date": "2026-12-21T10:00:00+01:00", "p_batt_forecast": "nan-ish"},
                ]
            },
        },
        "sensor.p_pv_forecast": {"state": "0.00", "attributes": {"forecasts": None}},
    }
    env = HomeAssistantMockEnv({"now": "2026-12-21T10:05:00+01:00", "states": states}).env
    assert env.from_string(_load_sensor_state_template()).render().strip() == "MODERATE"
