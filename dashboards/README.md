# Module: Lovelace Dashboards

This module contains Home Assistant Lovelace dashboard configurations designed for wall-mounted tablet displays (T65 kiosk) and mobile devices.

## Dashboard Overview

| File | Primary Use | Description |
| :--- | :--- | :--- |
| **`kiosk.yaml`** | Wall Tablet & Mobile | High-density, modular dashboard utilizing `decluttering_templates` and `kiosk-mode`. Provides room controls, heating/shutter state, energy flows, and appliance management. |
| **`uebersicht.yaml`** | Desktop & Administration | Broad system status and diagnostics overview. |

---

## Architecture & Versioning (`kiosk.yaml`)

### Modular Card Architecture
`kiosk.yaml` uses Home Assistant community cards (such as `custom:decluttering-card` and `custom:button-card`) to standardize visual design across room views (Living room, Kitchen, Bedrooms, Office, Garage, Energy).

### Energy Flow Card (Home view)
The energy overview uses the HACS card `custom:power-flux-card` (Lovelace resource required; replaces the former `energy_flow_section` / `energy_node_card` button-card templates).
- **Tap actions** navigate to the existing bubble-card pop-ups (defined once in view `home`): Solar `#energy-solar`, Grid `#energy-grid`, Battery `#energy-battery`, House `#energy-grid`, Wallbox `#appliance-wallbox`, Hot water `#appliance-boiler`, Dishwasher `#appliance-dishwasher`, Dryer `#appliance-dryer`, Washing machine `#appliance-washing-machine`.
- **Consumer status ring** (via `card_mod` -> `--consumer-N-color` / `--icon-consumer-N-color`, driven by the `input_select.*_emhass_status` helpers): `done` grey ring + faded icon, `running`/`surplus` green `#4caf50`, `wait` yellow `#ffc107`, `force`/`force-*` purple `#a855f7`.

### Ventilation Indicators
The dashboard shows whether a room needs ventilation and whether ventilating helps right now, for Wohnzimmer, Küche, Stefan, Simon, Lukas and Büro. Inputs are each room thermostat's relative humidity and the Thermal Comfort `*_ventilation_advice` sensor.
- **Single place of the limit**: `button_card_templates.ventilation_config` holds `vent_humidity_limit: 55` (% relative humidity) and the room list `vent_rooms`. `room_header_card` and `weather_footer_bar` inherit from it.
- **Need** (`mdi:window-open`): red above the limit, green at or below it (exactly 55 % is green).
- **Benefit** (`mdi:window-open` + `mdi:weather-windy`): green for `drier_outside`, red for `similar`, `more_humid_outside` and `condensation_risk`.
- **Grey `–`**: no valid humidity or advice value.
- **Room pages**: two header chips with text (`Lüften notwendig` / `Kein Bedarf`, `Lüften sinnvoll` / `Nicht lüften`), shown only if the card sets `vent_advice_sensor`.
- **Home view (weather card)**: two pills with room counts. The first counts rooms with need (green at 0, otherwise red). The second counts rooms with need **and** `drier_outside`; it is green if that count is at least 1, or, when no room has a need, if any room reports `drier_outside`, otherwise red. Rooms without a valid value are left out of the count; a pill is grey if no room has one.
- **Adding a room**: add the pair to `vent_rooms`, both entities to `triggers_update` of `weather_footer_bar`, and `vent_advice_sensor` to the room's header card. `tests/test_kiosk_ventilation.py` checks the room list and must be updated too.

### Centralized Version Footer
All dashboard views share a standardized version footer card referencing the decluttering template:
- **Location**: `dashboards/kiosk.yaml` under `decluttering_templates` -> `version_footer` -> `name` (around line 1183).
- **Format**: `vYYYYMM[-N]` (e.g. `v202610`).
- **Release Bumping**: Managed by the `publish-release` skill (Phase 3). When `kiosk.yaml` is modified during a release cycle, updating this single template automatically propagates the new version string across all views.

---

## Maintenance & Testing

1. Validate dashboard card references with the `ha-system-health` skill to prevent orphaned entity errors.
2. For specific entity bindings and card dependencies, consult the Knowledge Graph (`search_nodes(query="Dashboard")`).
