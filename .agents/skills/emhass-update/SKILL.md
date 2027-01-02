---
name: emhass-update
description: Safe, token-efficient, and verified update procedure for the EMHASS add-on in Home Assistant with automated backup, blueprint validation, and trace analysis.
---

# EMHASS Add-on Update

Update procedure for the Home Assistant EMHASS add-on (`5b918bf2_emhass` / `update.emhass_update`). Ensures local blueprint synchronization, automated snapshot backups, notification suppression during upgrade, and trace validation.

## Architecture Context
- **EMHASS Add-on:** Docker container under Supervisor (`slug: 5b918bf2_emhass`, REST port 5000).
- **Controller Blueprint:** `blueprints/automation/emhass_basic.yaml` (`automation.emhass_basic_automation`).
- **Sync Rule:** Live HA blueprints must stay strictly identical to local Git repository blueprints. Always sync via `ha_manage_blueprints` (SSH `admin` user lacks write permissions on `/config/blueprints/`).
- **Docs & Structure:** See [README.md](../../../README.md).

---

## 13-Step Update Procedure

### 1 & 2. Check Update Availability & Early Exit
```json
// Tool: ha_manage_updates
{ "action": "get", "entity_ids": ["update.emhass_update"] }
```
- If `installed_version == latest_version` or entity state is `"off"`, exit cleanly: *"No update available."*

### 3. Architecture & Dependency Review
Check [README.md](../../../README.md) for configured loads, sensor bindings, and active trigger blueprints (`emhass_basic_trigger.yaml`).

### 4. Docker Service & Local Tests
Before touching HA, verify the Docker engine and run local unit tests:
```powershell
docker info --format '{{.ServerVersion}}'
powershell -File tests/run_tests.ps1
```
All tests in `tests/test_emhass_basic.py` and `tests/test_multi_load.py` must pass.

### 5 & 6. Verify Versions
Record installed vs target version from `update.emhass_update` or:
```json
// Tool: ha_get_app
{ "slug": "5b918bf2_emhass", "source": "installed" }
```

### 7. Release Notes & Breaking Changes Analysis
Inspect release notes via `ha_manage_updates(action="get", entity_ids=["update.emhass_update"], include_release_notes=True)` or GitHub tags (`davidusb-geek/emhass`).
- **HTTP Status Codes:** EMHASS ≥v0.18 returns `200` instead of `201`. Ensure `blueprints/automation/emhass_basic.yaml` checks `response.status not in [200, 201]`.
- **API Token Authentication (EMHASS ≥v0.18.10):** Every request except `/healthz`, `/login` and `/logout` requires `Authorization: Bearer <token>`. `rest_command.emhass_rest_command` must include `headers: Authorization: !secret emhass_api_token` with `emhass_api_token: "Bearer <token>"` in `secrets.yaml`. Fallback: `EMHASS_API_AUTH_DISABLED=true` (not recommended).
- **Parameter Additions:** Verify `DEF_LOAD_ARRAY_PARAMS` in `emhass/utils.py` and `config_defaults.json`. The blueprint does not write the configuration: set new options in the EMHASS UI and update [examples/emhass.json](../../../examples/emhass.json). Only per-load arrays that need a runtime value belong in `result_data.optim`.
- **Private Data Folder (EMHASS ≥v0.20.0):** Generated files (`opt_res_latest.csv`, `plan_latest.json`, `last_run.json`, `action_logs.txt`, `battery_identification.json`, `.pkl` models) are written only to the private `/data` folder; `data_path` (`/share`) is input-only (CSV). Leftover copies in `/share` can be deleted. ML models are re-fitted automatically because the blueprint runs `forecast-model-fit` on every run; the battery identification starts from scratch (a stored estimate from `/share` is not read, and a first fit may be rejected by the sanity check, keeping the configured battery values).
- **`continual_publish` (EMHASS ≥v0.20.0):** The publish loop starts only if `continual_publish: true` is saved in `config.json` (set in the EMHASS UI, currently `false`); the blueprint does not send it and publishes by its own timer.
- **Frame & Host Guards (EMHASS ≥v0.20.0):** Embedding EMHASS from another origin/port (iframe/webpage card on `:8123` → `:5000`) is blocked unless `emhass_frame_ancestors` is set (e.g., `http://homeassistant.local:8123`). Access via non-local hostnames (Tailscale, Cloudflared, reverse proxy) may need `emhass_allowed_hosts`. Both add-on options are currently empty (unchanged behavior). Parameter limits (`PARAM_BOUNDS`) return `400` when exceeded.
- **ML Daily Lags (EMHASS ≥v0.22.0):** With 30 days of training data or more, `forecast-model-fit` automatically adds the same time of day of the 7 previous days to the lags (no option to disable it). Compare `Prediction R2 score` before and after the update; the first v0.22.0 fit here dropped from -0.14 to -3.96.
- **Load Names (EMHASS ≥v0.22.0):** New per-load array `deferrable_load_names` needs no blueprint padding, EMHASS pads it itself. The built-in scheduler (`scheduler_enabled`) is off by default and must stay off, the blueprint is the only scheduler.
- **Manual Trigger Mode:** If `automation_started_manually` is `log`, a manual `automation.trigger` only writes a log entry and never calls EMHASS. Set it to `all` temporarily for the test runs (Steps 8 and 11) and restore the original value in Step 13. While a manual run is active, the periodic trigger is skipped (`failed_single`, mode `single`); this is harmless.
- **Blueprint Sync:** When editing blueprints locally, update HA immediately:
  ```json
  // Tool: ha_manage_blueprints
  {
    "action": "save",
    "domain": "automation",
    "path": "emhass_basic.yaml",
    "overwrite": true,
    "yaml": "<local file content>"
  }
  ```

### 8. Pre-Update HA Test Run
1. Fetch config to ensure `automation_started_manually == "all"`:
   ```json
   // Tool: ha_config_get_automation
   { "identifier": "automation.emhass_basic_automation" }
   ```
2. Trigger the automation:
   ```json
   // Tool: ha_call_service
   { "domain": "automation", "service": "trigger", "entity_id": "automation.emhass_basic_automation" }
   ```
3. Verify trace via `ha_get_automation_traces(automation_id="automation.emhass_basic_automation", limit=1)`. All actions (`Forecast`, `Optimization`, `Publish`) must succeed (`execution: finished`).

### 9. Temporarily Disable Failure Notifications
Suppress failure notifications before the update:
1. Obtain current `config_hash` via `ha_config_get_automation(identifier="automation.emhass_basic_automation")`.
2. Disable failure notification:
   ```json
   // Tool: ha_config_set_automation
   {
     "identifier": "automation.emhass_basic_automation",
     "config_hash": "<config_hash>",
     "python_transform": "config['use_blueprint']['input']['enable_optim_failure_notification'] = False",
     "BestPracticeKey": "<key-from-ha_get_skill_guide>",
     "MandatoryBPS": false
   }
   ```
   *(If BestPracticeKey is needed, read `ha_get_skill_guide(file='references/triggers-and-conditions.md')` to obtain the hourly acknowledgment key).*

### 10. Perform EMHASS Update with Backup
1. Install update with mandatory backup:
   ```json
   // Tool: ha_manage_updates
   { "action": "install", "entity_ids": ["update.emhass_update"], "backup": true }
   ```
   *(Note: Service call may time out on client side while HA packages the backup archive. This is expected).*
2. Verify backup existence:
   ```json
   // Tool: ha_manage_backup
   { "scope": "snapshot", "action": "list" }
   ```
   Confirm a snapshot named `EMHASS <old_version>` exists.
3. Poll update status until `in_progress == false` and state is `"off"`:
   ```json
   // Tool: ha_get_state
   { "entity_id": "update.emhass_update" }
   ```
4. Verify add-on running status:
   ```json
   // Tool: ha_get_app
   { "slug": "5b918bf2_emhass", "source": "installed" }
   ```
   Confirm `state: "started"` and `version` matches target.

### 11. Post-Update Test Run & Trace Verification
1. Trigger automation:
   ```json
   // Tool: ha_call_service
   { "domain": "automation", "service": "trigger", "entity_id": "automation.emhass_basic_automation" }
   ```
2. Verify latest run in `ha_get_automation_traces(automation_id="automation.emhass_basic_automation", limit=1)`. Retrieve detailed trace by `run_id` to confirm all REST commands returned `200` (or `201`) and `script_execution == "finished"`.
   `automation.trigger` can time out on the client side while the run continues: poll the trace until `state` is `stopped`. The first optimization after a restart can take more than 60 s.
3. Check add-on logs:
   ```json
   // Tool: ha_get_logs
   { "source": "supervisor", "slug": "5b918bf2_emhass" }
   ```
   Verify solver status is `Optimal` and entities posted successfully.

### 12. Error Diagnostics & Remediation (If Needed)
- **Dry-Run API (EMHASS ≥v0.18.7):** `POST /api/v1/dry-run/<action>` (e.g., `/api/v1/dry-run/dayahead-optim`) solves and returns the plan directly in the HTTP response without writing any files or updating Home Assistant entities (`feat: dry run: POST /api/v1/dry-run/<action> solves and returns the plan, writing nothing`). Ideal for isolated root-cause analysis and testing runtime payloads without side effects.
- View container logs directly: `ssh homeassistant "docker logs addon_5b918bf2_emhass --tail 100"`
- Check stored JSON: `ssh homeassistant "cat /addon_configs/5b918bf2_emhass/config.json"` and compare with [examples/emhass.json](../../../examples/emhass.json). Inside the add-on the path is `/config/config.json` (EMHASS ≥v0.19 resolves it first, legacy `/share/config.json` second; verify in the add-on startup log line `The config path is`)
- Rollback if critical failure cannot be solved:
  ```json
  // Tool: ha_manage_backup
  { "scope": "snapshot", "action": "restore", "backup_id": "<backup_id>" }
  ```

### 13. Re-enable Failure Notifications
Restore the production notification setting:
```json
// Tool: ha_config_set_automation
{
  "identifier": "automation.emhass_basic_automation",
  "config_hash": "<config_hash>",
  "python_transform": "config['use_blueprint']['input']['enable_optim_failure_notification'] = True",
  "BestPracticeKey": "<key>",
  "MandatoryBPS": false
}
```
If `automation_started_manually` was modified in Step 8, restore its initial value.
Ensure local Git workspace is clean and committed.
