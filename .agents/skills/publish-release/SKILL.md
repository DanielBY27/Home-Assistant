---
name: publish-release
description: Interactive 8-phase release workflow to verify clean git status, run local Docker unit tests, bump changed blueprint and dashboard versions, sync them to Home Assistant, push 'develop', and force-publish the 'develop' state to 'main' with step-by-step user confirmation.
---

# Publish Release (`develop` → `main`)

This skill executes a structured, 8-phase release workflow that validates the repository state, runs all local Docker tests, versions modified automation blueprints, synchronizes them to Home Assistant, pushes `develop`, and publishes the release to `main` via `git reset --hard`.

> [!IMPORTANT]
> **Mandatory Step-by-Step Confirmation**: You **MUST** pause and ask the user for explicit confirmation before executing the actions in each phase. Never chain multiple phases automatically without user approval.

---

## Workflow Overview

```mermaid
flowchart TD
    P1["Phase 1: Verify clean 'develop' branch"] --> P2["Phase 2: Run all local Docker tests"]
    P2 --> P3["Phase 3: Bump blueprint versions, sync HA & commit"]
    P3 --> P4["Phase 4: git push origin develop"]
    P4 --> P5["Phase 5: git checkout main"]
    P5 --> P6["Phase 6: git reset --hard develop"]
    P6 --> P7["Phase 7: git push --force origin main"]
    P7 --> P8["Phase 8: git checkout develop"]
```

---

## Phase 1: Verify Local `develop` Branch Status

1. Check the active Git branch and working tree status:
   ```powershell
   git branch --show-current
   git status --porcelain
   ```
2. **Validation Rules**:
   - If the current branch is **not** `develop`, or if `git status --porcelain` returns any uncommitted/untracked changes, **abort immediately** and inform the user which files are uncommitted or which branch is currently active.
   - If the branch is `develop` and the working tree is completely clean, report the status to the user and ask for confirmation to proceed to **Phase 2**.

---

## Phase 2: Run All Local Tests (Docker)

1. Verify that the Docker engine is running and execute the full test suite inside the container:
   ```powershell
   docker info --format '{{.ServerVersion}}'
   .\tests\run_tests.ps1
   ```
2. **Validation Rules**:
   - If Docker is unavailable or any test fails, **abort the release immediately** and report the failure details to the user.
   - If all tests pass (`0 failed`), present the test summary to the user and ask for confirmation to proceed to **Phase 3**.

---

## Phase 3: Update Release Versions (Blueprints & Dashboards)

1. **Query Knowledge Graph for Registered Version Target Files**:
   Before updating files, query the persistent Knowledge Graph (`mcp/memory`) to confirm version locations and keys:
   ```json
   // Tool: search_nodes
   { "query": "version target" }
   ```
   Registered targets:
   - **Blueprints** (`blueprints/automation/*.yaml`):
     - Keys: `blueprint.name` suffix (around line 2, e.g., `(v202611)`) and `variables.blueprint_version` (around line 125-540).
   - **Kiosk Dashboard** (`dashboards/kiosk.yaml`):
     - Key: `button_card_templates.version_footer.name` (around line 1183), format `vYYYYMM[-N]`.

2. **Identify Changed Release Files**:
   Compare `main` and `develop` to find all blueprints or dashboards modified since the last release:
   ```powershell
   git diff --name-only main..develop -- blueprints/automation/*.yaml dashboards/kiosk.yaml
   ```
   *(If no versioned files changed between `main` and `develop`, inform the user and ask whether to skip version bumping or manually select files, then ask for confirmation to proceed to Phase 4).*

3. **Calculate Target Version String**:
   Determine the current year and month (`YYYYMM`, e.g., `202611` for November 2026).
   For each modified file, inspect its existing version:
   - **Case A — Existing base version is older than current `vYYYYMM`** (e.g., `v202610` when current month is `202611`):
     - New version: `vYYYYMM` (e.g., `v202611`).
   - **Case B — Existing base version already matches `vYYYYMM` without a patch suffix** (e.g., `v202611`):
     - Append `-1` → `vYYYYMM-1` (e.g., `v202611-1`).
   - **Case C — Existing version already has a patch suffix for current `vYYYYMM`** (e.g., `v202611-1` or `v202611-2`) **or is from a future month tag that matches**:
     - Increment the patch number by `+1` → `vYYYYMM-(N+1)` (e.g., `v202611-2`).
     *(Note: If an existing version has a newer `YYYYMM` than the current calendar month, preserve its `YYYYMM` and append/increment `-1` so versions never go backwards).*

4. **Present Proposed Version Changes & Confirm**:
   Show the user a summary table of affected files, old versions, and new target versions:
   | File | Target Location / YAML Key | Old Version | New Version |
   | :--- | :--- | :--- | :--- |
   | `blueprints/automation/...` | `blueprint.name` (~L2) & `blueprint_version` (~L125-540) | `v...` | `v...` |
   | `dashboards/kiosk.yaml` | `button_card_templates.version_footer.name` (~L1183) | `v...` | `v...` |

   Ask the user for confirmation before applying changes.

5. **Apply Changes, Sync to Home Assistant, Update Knowledge Graph & Commit**:
   Once confirmed:
   - **Blueprints**: Update both `name: ... (v...)` (~line 2) and `blueprint_version: v...` in each affected blueprint file.
     - Sync blueprints to Home Assistant via `scp`:
       ```powershell
       scp blueprints/automation/*.yaml homeassistant:/config/blueprints/automation/
       ```
     - Reload automations via `home_assistant`: `ha_call_service(domain="automation", service="reload", wait=false)`.
   - **Dashboards**: Update `name: vYYYYMM[-N]` under `button_card_templates.version_footer.name` (around line 1183) in `dashboards/kiosk.yaml`.
     - Deploy dashboard to Home Assistant via `home_assistant` (`ha_config_set_dashboard`):
       - Retrieve current config and `config_hash` via `ha_config_get_dashboard(url_path="dashboard-kiosk")`.
       - Read acknowledgment key via `ha_get_skill_guide` if needed for strict best practice mode (`BestPracticeKey`).
       - Apply updated version using `python_transform`:
         ```json
         // Tool: ha_config_set_dashboard
         {
           "url_path": "dashboard-kiosk",
           "python_transform": "config['button_card_templates']['version_footer']['name'] = 'vYYYYMM[-N]'",
           "config_hash": "<config_hash>",
           "BestPracticeKey": "<BestPracticeKey>"
         }
         ```
   - **Update Knowledge Graph (`mcp/memory`)**:
     - Update entities and observations (`add_observations` / `create_entities`) for all modified blueprints, dashboard targets, and `release_version_targets` with the new versions and approximate line numbers (e.g. `blueprints/automation/...` with lines ~2 and ~125-540, `dashboards/kiosk.yaml` line ~1183).
   - **Stage and Commit on `develop`**:
     - **Only after** the files and the Knowledge Graph have been updated, stage all modified files and commit:
       ```powershell
       git add blueprints/automation/*.yaml dashboards/kiosk.yaml .docker/data/memory/memory.json
       git commit -m "chore(release): bump modified blueprint and dashboard versions to <version> for main release"
       ```
   - Report commit hash, HA sync status, knowledge graph status, and ask for confirmation to proceed to **Phase 4**.

---

## Phase 4: Push `develop` to Remote

1. Ask the user for confirmation to push `develop` to `origin`.
2. Upon confirmation, run:
   ```powershell
   git push origin develop
   ```
3. Report the push output and ask for confirmation to proceed to **Phase 5**.

---

## Phase 5: Checkout `main` Branch

1. Ask the user for confirmation to switch from `develop` to `main`.
2. Upon confirmation, run:
   ```powershell
   git checkout main
   ```
3. Verify the active branch is `main` and ask for confirmation to proceed to **Phase 6**.

---

## Phase 6: Hard Reset `main` to `develop`

1. Show the current commit of `main` vs `develop` (`git rev-parse --short main develop`) and ask the user for confirmation to execute `git reset --hard develop` on `main`.
2. Upon confirmation, run:
   ```powershell
   git reset --hard develop
   ```
3. Verify `HEAD` now matches `develop` and ask for confirmation to proceed to **Phase 7**.

---

## Phase 7: Force Push `main` to Remote

1. Ask the user for explicit confirmation to force-push `main` to `origin` (`git push --force origin main`).
2. Upon confirmation, run:
   ```powershell
   git push --force origin main
   ```
3. Report the push result and ask for confirmation to proceed to **Phase 8**.

---

## Phase 8: Checkout `develop` Branch

1. Ask the user for confirmation to switch back to the `develop` branch.
2. Upon confirmation, run:
   ```powershell
   git checkout develop
   ```
3. Verify `git branch --show-current` is `develop` and `git status` is clean, then present a final release summary.
