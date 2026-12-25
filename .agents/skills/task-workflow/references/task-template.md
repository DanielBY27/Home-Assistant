# Task Document Templates

Write task documents in English and store them as `.agents/tasks/<kebab-case-name>.md`. Every package must be understandable without the chat history.
A German translation for reading is in [`task-template.de.md`](./task-template.de.md). This English version is authoritative. Change both files together.

## Short Form (one or two files, no new behaviour to design)

```markdown
# AI Task (Short Form): <title>

- **Status:** open | running | done
- **Goal:** <what and why, 1 to 2 sentences>
- **Files:** <paths>
- **Change:** <exact, with old and new values>
- **Roles:** <only the needed ones, e.g. developer → tester → deployment>
- **Skipped:** <role: reason>
- **Check command:** `<command>` → <expected result>
- **Rollback:** <step>

## Progress

| Role | Status | Loops | Result |
|---|---|---|---|

- [ ] <acceptance criterion>
```

## Full Form

```markdown
# AI Task: <title>

> Implemented with the `task-workflow` skill. This document is the only specification.

## 1. Goal and Decisions
<goal, then a table: topic | decision of the user>

## 2. Progress (maintained only by the orchestrator)
| # | Package | Role | Status | Loops (max. 3) | Result / open question | Date |
|---|---|---|---|---|---|---|
| 1 | Tests first | tester | open | 0/3 | | |
| 2 | Implementation | developer | open | 0/3 | | |
| 3 | Verification | tester | open | 0/3 | | |
| 4 | Documentation and memory list | documentation | open | 0/3 | | |
| 5 | Write memory (approval 1) | documentation | open | 0/3 | | |
| 6 | Deployment and commit (approval 2) | deployment | open | 0/3 | | |

Status: open, running, DONE, FAILED, BLOCKED, SKIPPED (with reason), waiting for approval

## 3. Specification
<behaviour, inputs, states, known pitfalls. Split into subsections so that each package needs only its own lines>

## 4. Test Matrix
<existing scenarios that change, and new cases>

## 5. Packages
### Package n: <name>
- **Role:**
- **Read:** <sections of this document, other files>
- **Files:** <what may be changed>
- **Check command:** `<command>` → <expected result>
- **Done when:**

## 6. Deployment and Rollback
<preconditions, backup, steps, live verification, exact rollback steps, commit message>

## 7. Out of Scope

## 8. Acceptance Criteria
- [ ] ...
- [ ] Cost measured with `tools/session_cost.ps1`: <orchestrator context, web calls>
```
