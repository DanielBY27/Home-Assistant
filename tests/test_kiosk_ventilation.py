"""Structure tests for the ventilation indicators on the kiosk dashboard.

The test container has no JavaScript engine, so only the YAML structure is
checked here. The display logic is verified live.
"""
import os
import re

import pytest
import yaml

DASHBOARD_PATH = os.path.join(os.path.dirname(__file__), "..", "dashboards", "kiosk.yaml")

HUMIDITY_LIMIT = 55

ROOM_SLUGS = ["wohnzimmer", "kuche", "stefan", "simon", "lukas", "buro"]

# humidity sensor -> ventilation advice sensor
ROOMS = {
    f"sensor.{slug}_thermostat_luftfeuchtigkeit":
        f"sensor.{slug}_{slug}_thermal_comfort_ventilation_advice"
    for slug in ROOM_SLUGS
}

EXISTING_FOOTER_TRIGGERS = [
    "weather.forecast_home_2",
    "sensor.thermometer_garden_temperatur",
    "sensor.thermometer_garden_luftfeuchtigkeit",
    "sensor.sun_next_rising",
    "sensor.sun_next_setting",
]

# Room pages that use the header card but have no ventilation indicators
TITLES_WITHOUT_VENTILATION = {
    "Elternschlafzimmer",
    "Garage & Mobilität",
    "Energie, Waschhaus & Technik",
}


@pytest.fixture(scope="module")
def raw_text():
    with open(DASHBOARD_PATH, encoding="utf-8") as handle:
        return handle.read()


@pytest.fixture(scope="module")
def dashboard(raw_text):
    return yaml.safe_load(raw_text)


@pytest.fixture(scope="module")
def templates(dashboard):
    return dashboard["button_card_templates"]


def walk(node):
    """Yield every mapping in the document."""
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from walk(value)
    elif isinstance(node, list):
        for item in node:
            yield from walk(item)


def parent_templates(card):
    parents = card.get("template", [])
    return [parents] if isinstance(parents, str) else parents


def code_of(template):
    """All JavaScript / HTML of the custom fields of a button-card template."""
    return "\n".join(str(value) for value in template.get("custom_fields", {}).values())


def header_cards(dashboard):
    return [
        node for node in walk(dashboard["views"])
        if "room_header_card" in parent_templates(node)
    ]


def test_ventilation_config_defines_limit_and_rooms(dashboard, templates):
    config = templates.get("ventilation_config")
    assert config is not None, "button_card_templates.ventilation_config is missing"
    assert set(config) == {"variables"}, "ventilation_config must contain only variables"

    variables = config["variables"]
    assert variables.get("vent_humidity_limit") == HUMIDITY_LIMIT

    rooms = variables.get("vent_rooms")
    assert isinstance(rooms, list) and len(rooms) == len(ROOMS)
    assert all(set(room) == {"hum", "advice"} for room in rooms)
    assert {room["hum"]: room["advice"] for room in rooms} == ROOMS

    definitions = [node for node in walk(dashboard) if "vent_humidity_limit" in node]
    assert len(definitions) == 1, "the humidity limit must be defined in exactly one place"


@pytest.mark.parametrize("name", ["room_header_card", "weather_footer_bar"])
def test_templates_inherit_config_and_read_limit(templates, name):
    template = templates[name]
    assert "ventilation_config" in parent_templates(template), \
        f"{name} does not inherit from ventilation_config"
    assert "variables.vent_humidity_limit" in code_of(template), \
        f"{name} does not read variables.vent_humidity_limit"


def test_header_cards_have_matching_advice_sensor(dashboard):
    cards = header_cards(dashboard)
    assert len(cards) == len(ROOMS) + len(TITLES_WITHOUT_VENTILATION)

    configured = {}
    for card in cards:
        variables = card.get("variables", {})
        title = variables.get("room_title")
        if title in TITLES_WITHOUT_VENTILATION:
            assert "vent_advice_sensor" not in variables, f"{title} must have no advice sensor"
        else:
            configured[variables.get("hum_sensor")] = variables.get("vent_advice_sensor")

    assert configured == ROOMS


def test_footer_triggers_update_contains_all_entities(templates):
    triggers = templates["weather_footer_bar"]["triggers_update"]
    expected = set(EXISTING_FOOTER_TRIGGERS) | set(ROOMS) | set(ROOMS.values())
    missing = sorted(expected - set(triggers))
    assert not missing, f"missing in triggers_update: {missing}"


def test_header_card_contains_ventilation_texts_and_icon(templates):
    code = code_of(templates["room_header_card"])
    patterns = {
        "Kein Bedarf": r"Kein Bedarf",
        "Lüften notwendig": r"Lüften notwendig",
        # Not satisfied by the tooltip "Lüften sinnvoll?" alone
        "Lüften sinnvoll": r"Lüften sinnvoll(?!\?)",
        "Nicht lüften": r"Nicht lüften",
        "mdi:weather-windy": r"mdi:weather-windy(?!-)",
    }
    missing = [name for name, pattern in patterns.items() if not re.search(pattern, code)]
    assert not missing, f"missing in room_header_card: {missing}"


def test_no_ventilation_need_entity_is_used(raw_text):
    assert "ventilation_need" not in raw_text


def test_weather_popup_has_no_thermal_comfort_entity(dashboard):
    popups = [
        node for node in walk(dashboard["views"])
        if node.get("card_type") == "pop-up" and node.get("hash") == "#weather-forecast"
    ]
    assert popups, "pop-up #weather-forecast not found"
    for popup in popups:
        assert "thermal_comfort" not in yaml.safe_dump(popup, allow_unicode=True)
