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

### Centralized Version Footer
All dashboard views share a standardized version footer card referencing the decluttering template:
- **Location**: `dashboards/kiosk.yaml` under `decluttering_templates` -> `version_footer` -> `name` (around line 1183).
- **Format**: `vYYYYMM[-N]` (e.g. `v202610`).
- **Release Bumping**: Managed by the `publish-release` skill (Phase 3). When `kiosk.yaml` is modified during a release cycle, updating this single template automatically propagates the new version string across all views.

---

## Maintenance & Testing

1. Validate dashboard card references with the `ha-system-health` skill to prevent orphaned entity errors.
2. For specific entity bindings and card dependencies, consult the Knowledge Graph (`search_nodes(query="Dashboard")`).
