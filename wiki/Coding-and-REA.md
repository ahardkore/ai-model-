# Coding and REA

Grove can work on code three ways: directly in its code workspace, with
the optional REA agent, and through the supervised improvement loop.

## Code workspace

Set the project root in App settings (`GROVE_PROJECT_ROOT`) or the
workspace picker. From the dashboard you can inspect project files,
draft and edit code, and run **approved** Python tests — approval is
the operator's, requested in the UI; arbitrary code does not execute
silently. Applications Grove builds are stored under the data folder's
applications area and can be launched from there. Background grammar:
see [docs/APPLICATION_CREATION.md](../docs/APPLICATION_CREATION.md) and
[docs/CODING_SKILLS.md](../docs/CODING_SKILLS.md). Code tests have their
own container image setting (`GROVE_CODE_TEST_IMAGE`); boards whose
profile refuses background work skip test runs with a reason.

## REA (optional coding agent)

REA is an external agent CLI Grove can delegate longer coding tasks
to. It is **off until an administrator turns it on**:

- Dashboard switch **Enable REA (administrator setting)**. Turning it
  on installs the pinned `rea-agents@7.1.0` privately for the current
  user (scripts disabled, nothing global, no shell), verifies it runs,
  and only then saves the setting. Failures save nothing and show REA's
  own error — for example, Node.js older than REA 7.1.0's floor
  (Node ≥ 22.23.4 / 24.22.1+ / 26.12.1+).
- Turning it off persists and blocks REA even if a launcher path is set
  in the environment.
- If never toggled, a `GROVE_REA_CLI` environment path is honored as a
  fallback for pre-managed installations.

Losing REA never loses Grove: chat, workspace and tools all work
without it.

## The improvement loop

The daily improvement runner (`daily_improvement.py`) is Grove's
supervised self-development:

1. Reads the plan in `improvement.json` (model, tasks, budgets).
2. Drafts changes, runs the relevant tests, and applies only changes
   that pass — with rollback snapshots kept.
3. Writes evidence and reports into its state folder (in the data
   folder), so every decision is auditable after the fact.

Controls: pause/resume and owner instructions from the dashboard
autonomy panel, or CLI equivalents:

```sh
python daily_improvement.py --pause
python daily_improvement.py --resume
python daily_improvement.py --status
python daily_improvement.py --briefing
```

Paused always wins, including over environment switches. Autonomy
needs a spare core (`GROVE_IDLE_AUTONOMY` in App settings) and never
crosses trust boundaries: it cannot enroll machines, spend secrets, or
disable its own pause. Background detail:
[docs/DAILY_IMPROVEMENT.md](../docs/DAILY_IMPROVEMENT.md),
[docs/AUTONOMY.md](../docs/AUTONOMY.md),
[docs/BOUNDED_AUTONOMY.md](../docs/BOUNDED_AUTONOMY.md).
