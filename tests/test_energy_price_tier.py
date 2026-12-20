import datetime
from zoneinfo import ZoneInfo

import pytest
import yaml

from ha_mock import HomeAssistantMockEnv

SENSOR_YAML_PATH = "examples/sensors/energy_price_tier.yaml"
TZ_BERLIN = ZoneInfo("Europe/Berlin")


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


def _render_tier(now_iso, tibber_state, price_data, tibber_attrs=None, prev_tier=None):
    """Render the tier template. prev_tier=None means no `this` (startup);
    otherwise `this.state` is the previous tier (as HA provides it)."""
    mock_data = {
        "now": now_iso,
        "states": {
            "sensor.tibber27a_strompreis": {
                "state": tibber_state,
                "attributes": tibber_attrs or {},
            },
            "sensor.tibber_rohdaten_cache": {
                "state": "ok",
                "attributes": {"price_data": price_data},
            },
        },
    }
    env = HomeAssistantMockEnv(mock_data).env
    template = env.from_string(_load_sensor_state_template())
    if prev_tier is None:
        return template.render().strip()
    return template.render(this={"state": prev_tier}).strip()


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


def test_cheap_night_with_expensive_day_is_moderate():
    # Today + tomorrow (192 slots of 15 min): night 0.42..0.48, day peak 1.30
    slots = _generate_slots(
        "2026-12-03T00:00:00+01:00",
        192,
        lambda dt, _: 0.42 if dt.hour < 6 else (1.30 if 16 <= dt.hour < 20 else 0.85),
    )
    tier = _render_tier("2026-12-03T02:00:00+01:00", "0.45", slots)
    assert tier == "MODERATE"


def test_cheap_night_below_fixed_threshold_is_low_cost():
    slots = _generate_slots(
        "2026-12-03T00:00:00+01:00",
        192,
        lambda dt, _: 0.25 if dt.hour < 6 else 0.90,
    )
    assert _render_tier("2026-12-03T02:00:00+01:00", "0.25", slots) == "LOW_COST"
    assert _render_tier("2026-12-03T02:00:00+01:00", "0.30", slots) == "LOW_COST"
    assert _render_tier("2026-12-03T02:00:00+01:00", "-0.02", slots) == "LOW_COST"


def test_price_above_max_limit_is_always_high_cost():
    # Even if 0.61 is the minimum in a very expensive window (0.61..1.40), hard cap applies
    slots = _generate_slots(
        "2026-12-03T00:00:00+01:00",
        192,
        lambda dt, _: 0.61 if dt.hour < 6 else 1.40,
    )
    tier = _render_tier("2026-12-03T02:00:00+01:00", "0.61", slots)
    assert tier == "HIGH_COST"


def test_afternoon_with_tomorrow_prices_uses_rolling_window():
    # Earlier today (before 16:00) was very cheap (0.20), which would push 0.48 above 25% if full cache were used.
    # Within the 24h rolling window (16:00 today .. 16:00 tomorrow, >= 48 slots), prices span 0.45..1.25 -> 0.48 is ~3.75% -> MODERATE.
    slots = _generate_slots(
        "2026-12-03T00:00:00+01:00",
        192,
        lambda dt, _: (
            0.20
            if (dt.day == 3 and dt.hour < 15)
            else (0.45 if (dt.day == 4 and dt.hour < 6) else 1.25)
        ),
    )
    tier = _render_tier("2026-12-03T16:00:00+01:00", "0.48", slots)
    assert tier == "MODERATE"


def test_evening_without_tomorrow_prices_falls_back_to_full_cache():
    # Only today's 96 slots exist (no tomorrow prices published yet).
    # At 21:00 only 13 slots remain in the rolling window (< 48 min_window_slots).
    # In the last 3h alone (21:00..23:45), prices are 0.50..0.58 -> 0.51 would be 12.5% (MODERATE).
    # Across the full day cache, morning was 0.32 and afternoon 0.58 -> 0.51 is ~73% -> HIGH_COST.
    slots = _generate_slots(
        "2026-12-03T00:00:00+01:00",
        96,
        lambda dt, _: (
            0.32
            if dt.hour < 12
            else (0.58 if dt.hour < 21 else (0.50 if dt.hour == 21 else 0.58))
        ),
    )
    tier = _render_tier("2026-12-03T21:00:00+01:00", "0.51", slots)
    assert tier == "HIGH_COST"


def test_empty_cache_falls_back_to_tibber_sensor_attributes():
    # Cache empty -> fall back to sensor min_price/max_price
    tier_mod = _render_tier(
        "2026-12-03T02:00:00+01:00",
        "0.42",
        [],
        tibber_attrs={"min_price": 0.40, "max_price": 1.20},
    )
    assert tier_mod == "MODERATE"

    # Cache empty and no fallback attributes -> spread == 0 -> HIGH_COST (conservative)
    tier_high = _render_tier("2026-12-03T02:00:00+01:00", "0.42", [])
    assert tier_high == "HIGH_COST"


def test_malformed_cache_entries_do_not_raise_type_error():
    valid_slots = _generate_slots(
        "2026-12-03T00:00:00+01:00",
        96,
        lambda dt, _: 0.40 if dt.hour < 6 else 1.20,
    )
    corrupted_slots = [
        {"start_time": None, "price": 0.10},
        {"start_time": "not-a-timestamp", "price": 0.10},
        {"price": 0.10},
        {"start_time": "2026-12-03T03:00:00+01:00", "price": "invalid"},
        {"start_time": "2026-12-03T03:15:00+01:00", "price": None},
    ] + valid_slots
    tier = _render_tier("2026-12-03T02:00:00+01:00", "0.45", corrupted_slots)
    assert tier == "MODERATE"


@pytest.mark.parametrize("invalid_state", ["unavailable", "unknown", "", "not_a_number"])
def test_invalid_tibber_price_returns_high_cost(invalid_state):
    slots = _generate_slots("2026-12-03T00:00:00+01:00", 96, lambda dt, _: 0.40)
    tier = _render_tier("2026-12-03T02:00:00+01:00", invalid_state, slots)
    assert tier == "HIGH_COST"


def test_zero_spread_returns_high_cost():
    # Flat price 0.45 across the whole window -> spread == 0 -> conservative HIGH_COST
    slots = _generate_slots("2026-12-03T00:00:00+01:00", 192, lambda dt, _: 0.45)
    tier = _render_tier("2026-12-03T02:00:00+01:00", "0.45", slots)
    assert tier == "HIGH_COST"


def test_current_tibber_price_included_in_min_max():
    # Cache has flat 0.80, current tibber_price is 0.40 -> including tibber_price gives min=0.40, max=0.80, pos=0.0 -> MODERATE
    slots = _generate_slots("2026-12-03T00:00:00+01:00", 192, lambda dt, _: 0.80)
    tier = _render_tier("2026-12-03T02:00:00+01:00", "0.40", slots)
    assert tier == "MODERATE"


# --- Hysteresis and minimum spread -------------------------------------------------
# Reference window: min 0.33, max 0.43 -> spread 0.10 (= min_moderate_spread), nominal limit 0.355,
# half band 0.005 -> enter MODERATE <= 0.350, leave MODERATE > 0.360.
NOW_ISO = "2026-12-03T02:00:00+01:00"


def _band_slots(price_min, price_max):
    """192 slots at price_max with a single price_min slot inside the rolling window."""
    return _generate_slots(
        "2026-12-03T00:00:00+01:00",
        192,
        lambda dt, idx: price_min if idx == 20 else price_max,
    )


@pytest.mark.parametrize(
    "prev_tier, price, expected",
    [
        # T1/T2: entering MODERATE needs nominal limit - half band
        ("HIGH_COST", "0.353", "HIGH_COST"),
        ("HIGH_COST", "0.349", "MODERATE"),
        # T3/T4: leaving MODERATE needs nominal limit + half band
        ("MODERATE", "0.358", "MODERATE"),
        ("MODERATE", "0.361", "HIGH_COST"),
        ("LOW_COST", "0.358", "MODERATE"),
        # T7: unknown predecessor falls back to the nominal limit
        (None, "0.353", "MODERATE"),
        (None, "0.357", "HIGH_COST"),
        ("unknown", "0.353", "MODERATE"),
        ("unavailable", "0.357", "HIGH_COST"),
        ("", "0.353", "MODERATE"),
    ],
)
def test_hysteresis_band_around_nominal_limit(prev_tier, price, expected):
    slots = _band_slots(0.33, 0.43)
    assert _render_tier(NOW_ISO, price, slots, prev_tier=prev_tier) == expected


@pytest.mark.parametrize("start_tier", ["MODERATE", "HIGH_COST"])
def test_price_jitter_inside_band_causes_no_tier_change(start_tier):
    # T5/T6: replay of the 2026-12-20 10:15-10:45 pattern (+-0.3 ct jitter at the limit)
    slots = _band_slots(0.33, 0.43)
    tier = start_tier
    seen = []
    for price in ["0.353", "0.357", "0.352", "0.356", "0.354", "0.358", "0.352"]:
        tier = _render_tier(NOW_ISO, price, slots, prev_tier=tier)
        seen.append(tier)
    assert set(seen) == {start_tier}


def test_hard_limits_ignore_previous_tier():
    slots = _band_slots(0.29, 0.43)
    # T8: fixed cheap threshold always wins
    assert _render_tier(NOW_ISO, "0.30", slots, prev_tier="HIGH_COST") == "LOW_COST"
    assert _render_tier(NOW_ISO, "0.29", slots, prev_tier="HIGH_COST") == "LOW_COST"
    # T9: hard price ceiling always wins
    slots_high = _band_slots(0.55, 0.90)
    assert _render_tier(NOW_ISO, "0.61", slots_high, prev_tier="MODERATE") == "HIGH_COST"


@pytest.mark.parametrize("invalid_state", ["unavailable", "unknown", "not_a_number"])
def test_invalid_price_is_high_cost_even_after_moderate(invalid_state):
    # T10
    slots = _band_slots(0.33, 0.43)
    assert _render_tier(NOW_ISO, invalid_state, slots, prev_tier="MODERATE") == "HIGH_COST"


@pytest.mark.parametrize(
    "prev_tier, price, expected",
    [
        # T11: wide spread 0.60 -> half band 5% = 0.03 (min 0.005 does not apply)
        # nominal limit 0.46, enter <= 0.43, leave > 0.49
        ("MODERATE", "0.485", "MODERATE"),
        ("MODERATE", "0.495", "HIGH_COST"),
        ("HIGH_COST", "0.44", "HIGH_COST"),
        ("HIGH_COST", "0.425", "MODERATE"),
    ],
)
def test_half_band_scales_with_spread(prev_tier, price, expected):
    slots = _band_slots(0.31, 0.91)
    assert _render_tier(NOW_ISO, price, slots, prev_tier=prev_tier) == expected


def test_minimum_spread_disables_moderate():
    # T12: spread 0.07 < 0.10 -> a grid charge would not cover round-trip losses
    assert _render_tier(NOW_ISO, "0.331", _band_slots(0.33, 0.40)) == "HIGH_COST"
    assert (
        _render_tier(NOW_ISO, "0.331", _band_slots(0.33, 0.40), prev_tier="MODERATE")
        == "HIGH_COST"
    )
    # T13: spread exactly 0.10 is allowed (inclusive)
    assert _render_tier(NOW_ISO, "0.331", _band_slots(0.33, 0.43)) == "MODERATE"
    # just below: 0.0999
    assert _render_tier(NOW_ISO, "0.331", _band_slots(0.33, 0.4299)) == "HIGH_COST"


def test_minimum_spread_does_not_affect_fixed_cheap_threshold():
    # LOW_COST is an absolute criterion, independent of the spread
    assert _render_tier(NOW_ISO, "0.25", _band_slots(0.25, 0.30)) == "LOW_COST"


def test_zero_spread_after_moderate_is_high_cost():
    # T14
    slots = _generate_slots("2026-12-03T00:00:00+01:00", 192, lambda dt, _: 0.45)
    assert _render_tier(NOW_ISO, "0.45", slots, prev_tier="MODERATE") == "HIGH_COST"
