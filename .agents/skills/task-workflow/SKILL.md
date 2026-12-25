---
name: task-workflow
description: Mandatory workflow for every change in this repository or on Home Assistant. Covers the task document in .agents/tasks/, the designer and orchestrator roles of the main session, the four role agents (developer, tester, documentation, deployment), delegation, loop, approval and cost rules, and the procedure skills that are exempt.
---

# Task Workflow

**No implementation without a task document in `.agents/tasks/`.** Small changes use the short form. Only the exemptions in section 1 run without one.

**Language:** task documents, agent prompts, agent reports, and files under `logs/` are written in English, so that other contributors can follow them. Only the chat with the user is in German. The only German file is the translated template [`task-template.de.md`](./references/task-template.de.md).

## 1. Exemptions

Procedure skills are their own specification. Run them directly in the main session, without a task document or role agents. Their own approvals and stop rules still apply.

| Skill | Runs without a task document | Needs a task document |
|---|---|---|
| `publish-release` | whole procedure | never |
| `emhass-update` | whole procedure including backup and verification | blueprint or payload changes required by the update |
| `ha-system-health` | audit and report | repairs that follow from it |
| `ha-dashboard-update` | validating, diffing and deploying a finished dashboard | changes to dashboard content (short form) |

- Questions, analyses without changes, and recurring reports with fixed instructions are also exempt.
- If a procedure needs a change its skill does not describe, stop and create a task document for that change.
- Knowledge skills (`emhass-develop`, `home-assistant-best-practices`, `ha-bubble-dashboard`) are not exemptions.
- Add new procedure skills to this table.

## 2. Phases

1. **Design** (main session as designer): clarify open questions with the user, then write the document from [`task-template.md`](./references/task-template.md). End with the start sentence for phase 3, for example: `Implement .agents/tasks/<name>.md as orchestrator.`
2. **Cut:** ask the user to type `/clear`. Suggest `/compact` only if knowledge is needed that cannot go into the document. An agent cannot trigger either command.
3. **Implementation** (fresh main session as orchestrator), strictly one package after another:
   1. `tester` writes the tests first and confirms that they fail for the expected reason
   2. `developer` implements until they pass
   3. a fresh `tester` verifies the specification and the full suite
   4. `documentation` updates the Markdown files and returns the list of memory changes
   5. **Approval 1:** the user approves the memory list, then a fresh `documentation` agent writes exactly that list
   6. **Approval 2:** the user approves deployment and commit, based on the test result, then `deployment` runs

   Mark steps that are not needed as `SKIPPED` with a reason.
4. **Archive:** when all acceptance criteria are met, move the document to `.agents/tasks/archive/` and fix its relative links. If observations are still due, keep it with status `OBSERVING` and the due date.

## 3. Roles

Designer and orchestrator are roles of the main session, because only the main session can ask the user and start agents. The other roles are defined in [`.claude/agents/`](../../../.claude/agents/).

| Role | May write | Home Assistant | Web |
|---|---|---|---|
| Designer | `.agents/tasks/` | read | yes |
| Orchestrator | `.agents/tasks/` | read | only if the document requires it |
| `developer` | repository except `tests/`, `.agents/tasks/`, submodules, `memory.json` | read | no |
| `tester` | `tests/`, `tools/`, `logs/` | read | no |
| `documentation` | `*.md` except submodules and `.agents/tasks/`; memory MCP after approval | read | no |
| `deployment` | no files, only the git commit | write after approval | no |

Clients without these agent files (Cline, Antigravity) play the roles one after another with the same limits.

## 4. Delegation

Never start a generic agent or a fork for a package. Give every call only:

1. **Package:** path of the task document and the line ranges this role needs. Do not copy the specification or the chat history.
2. **Files:** the relevant files.
3. **Success condition:** the exact check command and the expected result, defined before the start.
4. **Loop count** so far, and after a failure the correction from section 5.

`documentation` gets only its allowed paths and the instruction to use `git diff HEAD` and `git status --short` (new files are missing from the diff). Never tell it what changed.

## 5. Loops and Failures

- One loop is "change or check, then verify". **At most 3 loops per package**, counted across all agents that work on it. Never reset the counter by starting a new agent.
- `FAIL` from the tester: start a fresh agent for the package at fault. Do not reuse the old prompt. Add: `Previous attempt failed because of [error]. Focus only on this and avoid [approach].`
- After loop 3: stop, mark the package `FAILED`, and give the user the attempts, the suspected cause and a concrete question.
- Contradiction or missing decision: the agent reports `BLOCKED` at once and does not guess. The orchestrator asks the user. Only the user's answer resets the counter.
- Never weaken, skip or delete a test to get a pass.

## 6. Check After Every Package

The orchestrator compares `git status --short` with the paths the role may write. The path hook only sees `Edit` and `Write`, not shell commands. Git ignores `.agents/tasks/` and `logs/`, so changes there do not show up.
On a violation, stop and show the user the files. Do not revert them on your own.

## 7. Cost Rules

The prompt cache expires after about 5 minutes. When the orchestrator waits longer for an agent, its whole context is written again. A small context is therefore the biggest saving.

- The orchestrator reads the task document and the agent reports. It does not read blueprints, diffs, logs or traces. Target: below 80,000 tokens of context.
- Agent reports have at most 25 lines. Longer evidence goes into a file under `logs/`.
- Read only the needed line ranges. Limit test output to the last 15 lines and search `debug.log` for failures.
- Never run two test runs at the same time, they share `debug.log`.
- After the run, execute `.\tools\session_cost.ps1` and note the result in the task document.
