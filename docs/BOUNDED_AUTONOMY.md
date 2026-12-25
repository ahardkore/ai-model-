# Bounded autonomy: 20 improvements

These improvements extend the existing development-only experiment loop. They never deploy to source, merge a generated candidate, install a dependency, download a model, or grant host/network permissions. The owner still selects the model, task scope and test environment. Passing selected tests is not proof of application-wide correctness.

## The 20 implemented improvements

| # | Improvement | Behavior |
|---|---|---|
| 1 | Matching checkpoint resume | `--resume-experiment [ID]` reuses completed stages in the same experiment folder only when selected source, references, held-out tests, task configuration, model configuration and test environment match. Manual runs remain fresh unless explicitly resumed; idle work resumes matching checkpoints by default. `--fresh` explicitly bypasses resume and the same-day gate. |
| 2 | Explicit flaky-test detection | Enhanced coding runs classify mixed ordinary pass/fail samples as `flaky_tests`. Setup/import failures and infrastructure faults are reported separately. Flaky evidence stops before relying on the comparison and does not count as a model failure. |
| 3 | Owner-selected held-out suite | `heldout` accepts up to eight separate `test*.py` files. They run in separate baseline/candidate workspaces, never enter model-visible targets, references, task fields or evidence prompts, and a failed candidate cannot become awaiting review. Raw held-out output stays in the private experiment report. |
| 4 | Bounded owner task types | `task_type` accepts `coding`, `documentation`, `dependency_audit` and `research`. Coding requires isolated tests. The other types default to local static checks; documentation checks scoped links, dependency audits inventory imports/declarations, and research requires exact local citations and quotations. No network or dependency installation is enabled. |
| 5 | Owner acceptance checks | `acceptance_checks` are explicit, unique IDs with evidence `baseline`, `candidate`, `reproduction`, `heldout` or `review` and expected `passed`, `failed` or `approved`. They are evaluated from recorded evidence, not model claims, and never passed to the model. Unmet/not-verified checks block review. |
| 6 | Per-task operation/time budgets | `limits` supports `model_stages`, `model_calls`, `test_runs` and `seconds`; `task_limits` sets plan defaults, and task values override them. Model stages are logical stages; actual model calls are also counted in the CLI. Test retries count individually. Counters and elapsed time survive matching resume. |
| 7 | Global budget preflight | The minimum model calls, test runs and conservative runtime reservations are compared with daily global budgets before starting work. The existing global reservations still apply before every operation. Set `preflight_budgets: false` for an advisory-only preview; it does not disable global enforcement. |
| 8 | Owner diff line limit | `max_diff_lines` (plan or task) blocks application when additions plus deletions exceed the owner limit. The report shows per-file additions/deletions and total changed lines. Zero means no extra limit. |
| 9 | Risky Python call guard | Newly introduced `eval`, `exec`, subprocess, destructive filesystem, socket and common HTTP calls require owner review before application. Existing calls are not newly flagged. This is an AST advisory guard, not a security guarantee. |
| 10 | Scoped source diagnostics | The offline scope view reports selected targets, references and held-out paths as present, missing or unsafe/unreadable. Missing references/held-out files fail closed; missing targets can be created only in the separate development workspace. |
| 11 | Normalized failure signatures | Recognized failure signatures ignore paths, line numbers, memory addresses and timestamps so the same observed failure can be recognized across attempts without exposing raw paths to planner history. |
| 12 | Bounded transient-runner retry | Only a runner's explicit `retryable: true` completion classified as an infrastructure fault is retried, at most twice with bounded backoff. Ordinary failures and unknown/submitting/queued/running remote receipts are never replayed. The local Docker runner marks only a known no-daemon completion when cleanup is confirmed. |
| 13 | Explicit unittest counts | Baseline, candidate and held-out output reports discovered tests, failures, errors, skips and retry count when present. No count is invented when output is absent or unrecognized. |
| 14 | Prompt-size telemetry | Bounded drafting/repair telemetry reports requested and sent character counts and whether truncation occurred. It records sizes only, never prompt contents or model thoughts. |
| 15 | Owner evidence summary CLI | `--evidence ID` returns an exact experiment's bounded decision, checkpoint, held-out status, flakiness, budgets, diff, safety, acceptance and workflow metadata. It does not include raw held-out output or arbitrary files. |
| 16 | Offline doctor | `--doctor` checks plan validation, owner-selected model configuration, local runner availability and selected scope without starting a model, Docker, a service or network work. Static-only workflows do not require Docker. |
| 17 | Read-only retention preview | `--retention-preview DAYS` lists old terminal experiment folders and sizes without deleting anything. The latest report and running/review-held work are excluded. Owner retention remains separate. |
| 18 | Failure cooldown | Optional plan/task `failure_cooldown_seconds` prevents an unchanged failed task from being immediately selected again. Source changes release it; `--fresh` explicitly bypasses it. It is distinct from scheduler launch-failure cooldown. |
| 19 | Immutable-reference integrity | Selected reference files are checked again in the development workspace before review. A mutation becomes `reference_conflict`; the candidate is not trusted and deployment remains manual. |
| 20 | Checkpoint visibility | Activity's **Experiment policy & evidence** section shows completed/reused stages, in-flight status, workflow, flakiness, held-out status, changed-line count, reference integrity and acceptance progress. It never renders model thoughts or raw held-out output. |

## Usage

```sh
python daily_improvement.py --doctor
python daily_improvement.py --resume-experiment
python daily_improvement.py --resume-experiment 2026-12-23-012345abcdef
python daily_improvement.py --fresh
python daily_improvement.py --evidence 2026-12-23-012345abcdef
python daily_improvement.py --retention-preview 30
```

`--resume` remains the owner-control command: it allows future autonomous steps but does not start a run. `--resume-experiment` explicitly continues matching recorded work, including a same-day interrupted report or an idle checkpoint for the same configured scope. An unknown in-flight operation is not replayed; inspect the evidence and start fresh if appropriate. Idle work resumes matching checkpoints by default; set `resume_checkpoints: false` to start fresh instead. Terminal reports are not resumed.

## Example owner-selected task

```json
{
  "goal": "Correct a reproducible scoped defect without changing public behavior.",
  "task_type": "coding",
  "targets": ["app.py"],
  "references": ["test_app.py"],
  "heldout": ["tests/test_owner_hidden.py"],
  "acceptance_checks": [
    {"id": "candidate", "evidence": "candidate", "expected": "passed"},
    {"id": "hidden", "evidence": "heldout", "expected": "passed"}
  ],
  "limits": {"model_stages": 4, "model_calls": 6, "test_runs": 14, "seconds": 900},
  "max_diff_lines": 150,
  "failure_cooldown_seconds": 300
}
```

For documentation, dependency audits and cited research, select `task_type` explicitly. A static task needs an explicitly configured model to draft, but no Docker. The task's existing `task_kind` routing label can be set separately; if omitted it defaults to `task_type`. Static checks are not behavior tests. Research references must be local owner-provided files; a candidate must cite an exact filename and an exact quotation from one of those files. External links are not fetched or verified.

`heldout` is isolated from model context, not a secret store for sensitive data. Do not select credentials or private material as test fixtures. The private experiment report can retain raw test output for owner diagnosis; Activity and the bounded evidence CLI omit it.
