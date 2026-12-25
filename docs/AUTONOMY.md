# Grove autonomy: operation and delivered scope

The 20-item roadmap now has bounded implementations integrated into the existing development experiment path. They do **not** grant automatic deployment, unrestricted administration, arbitrary commands, new network targets, or new filesystem scopes. Model review is advisory, not a proof of correctness or an owner approval.

See [Bounded autonomy: 20 improvements](BOUNDED_AUTONOMY.md) for matching checkpoint resume, explicit flaky/held-out evidence, owner task types, budgets, acceptance checks and offline diagnostics.

## Configure idle goals

On the **local dashboard**, open **Conversation settings → Autonomous idle work & goals → Load goals & settings**.

You can add/remove goals, edit their text, priority and acceptance criteria, select an existing task scope, choose dependencies, enable/disable goals, and mark completion after owner verification. Dependency cycles, unknown IDs, duplicate IDs and invalid scopes are rejected. Completed goals are not selected; dependent goals wait for owner-verified completion. Unchecking completion makes a recurring goal eligible again. At least one goal must remain; all may be disabled. Settings are installation-wide, not conversation-specific. Saves carry a revision: a stale tab receives a conflict instead of overwriting newer settings. Its edits remain visible so the owner can copy them, reload and merge.

Defaults:

- Idle delay: **300 seconds**, adjustable from 60 to 86,400.
- Attempted idle launches: **3 per UTC day**, adjustable from 1 to 24.
- Daily operation-time reservations: **3,600 seconds**.
- Daily model calls: **24** (includes reproduction, planning, drafting, repair and review).
- Autonomy storage admission limit: **256 MiB**.
- Concurrent worker operations: **1**. This implementation deliberately stays serial.

Settings are private in `grove-data/autonomy-settings.json`. Development state, receipts, budgets and evidence are under `grove-data/improvement/`. Goals are bound to existing `improvement.json` tasks: goal text cannot grant paths or shell commands. Goal identity survives wording/priority changes.

The shipped plan enables `evidence_workflow` with three repeated measurements, but **has no configured coding model**. Set `improvement.json`'s `model` to an already-installed coding-capable model name in `settings.json`, and configure the existing trusted local Docker test image or registered test workers. Nothing downloads models/images or installs services automatically.

## What idle means

The local dashboard must remain running. The scheduler checks every 15 seconds. Dashboard pointer/key/visibility activity and foreground API requests update an activity timestamp; no typed text, key identity, or mouse coordinates are collected. Active assistant operations, training, imports, evaluations, model setup and analysis jobs keep the dashboard busy. History/job-status polling alone does not prevent idle work.

This is **dashboard activity**, not an OS-wide keyboard/mouse detector. A different application or standalone CLI can be busy without Grove knowing it. The explicit `daily_improvement.py --idle` CLI initializes default idle settings when missing; it still needs a dashboard activity marker to confirm inactivity. It does not enable the daily timer or start a model just to inspect priorities.

Idle jobs yield at existing owner checkpoints when activity returns, idle work is disabled, or dashboard inactivity can no longer be confirmed. An explicit owner pause is separate: it stops new autonomous steps until resumed. Every isolated test invocation, including each repeated benchmark sample and separate reproduction run, rechecks owner/idle state before reserving resources or starting. An already-accepted remote job or in-flight inference/test may finish first. Pause is cooperative, not a remote emergency kill. Activity reports automatic yields as `yielded` with the reason (`waiting_for_idle`, `disabled`, or `activity_unavailable`), and owner stops as `paused`; unreadable owner controls are separately identified and require an explicit Pause/Resume to recover. Older idle-yield reports may show `idle_conditions` because their original message did not reliably distinguish the cause. Yields retain recorded evidence, do not count as model failures, and a later idle invocation resumes matching checkpoints by default; older reports without checkpoints and ordinary manual invocations start fresh unless explicitly resumed. Each idle child has a 30-minute limit measured with a monotonic clock, and is terminated/reaped on dashboard shutdown. Child supervision continues while foreground work is busy, so returning to the dashboard cannot disable the timeout watchdog. Activity shows the scheduler state, explicit setup/launch errors and the last observed process exit, even when foreground work is busy. Logs rotate between launches at approximately 1 MiB. On platforms without process groups, shutdown terminates only the directly owned child; already-started external operations are not guaranteed to stop.

Daily launch accounting and cooldowns persist. A failed process launch consumes **one** attempted launch and retries no earlier than five minutes later, subject to the daily budget. Invalid plan/settings, unavailable model configuration and a missing local test runner/image do not consume a launch; correcting them allows admission again. Before launch, the scheduler checks the owner-configured local Docker image read-only, or validates the explicit inventory when tests use registered workers. It does not pull images or contact workers for this check; an unavailable runner is rechecked after about 60 seconds. Missing/corrupt activity markers fail closed until dashboard activity restores them. Corrupt scheduler state or an invalid launch budget is different: it fails closed for that UTC day and is shown as unavailable rather than 24 actual launches; owner inspection/repair is required. After a coordinator restart, an unknown reservation is not retried within 30 minutes; once that window passes and the experiment lock is free, Activity records that prior process status is unknown before a new admission.

When the autonomous planner is enabled, idle work skips unchanged candidates that still need owner review; if every enabled goal is held, it does not start a child or consume a launch. A later failed or manual attempt does not clear an earlier unresolved candidate for the same source; if several candidates match, any unresolved or accepted one keeps the hold. Owner rejection releases that candidate for retry; an accepted unchanged candidate remains held until source changes or the owner explicitly runs a manual experiment on a later UTC day. Goals can still be marked complete in Settings. A new source digest releases the hold; reverting to an earlier digest restores its matching hold. An interrupted experiment from a prior UTC day is recorded as interrupted before a normal fresh experiment starts; its separate evidence is retained. An explicit matching checkpoint resume can continue completed stages; unknown in-flight work is not replayed.

The existing explicitly installed daily timer is separate: it runs its configured tasks, not Settings' idle goals. This update does not install or enable that timer.

## The 20 capabilities

| # | Capability | Delivered implementation |
|---|---|---|
| 1 | Persistent goals | Settings-managed text, priority, criteria, scope, dependencies, enablement, owner completion, and historical attempt counts. |
| 2 | Regression intake | Ordinary baseline/candidate failures and raised runner exceptions create deduplicated proposed regression records. Returned runner faults (timeouts, Docker errors, no tests or invalid evidence) are recorded separately and do not become code regressions or model failures. Deterministic evaluation CLI failures and dashboard evaluation-job errors also create metadata-only proposals. No prompts, user text or test output is copied into the intake ledger. Scoped failures increase planner priority. Unscoped evaluation proposals require owner mapping before becoming executable work. |
| 3 | Dependency planning | Validated acyclic goal graph; eligibility waits for owner-completed prerequisites. |
| 4 | Idle scheduling | Persistent activity timestamps, foreground/background job awareness, cooperative yield, cooldown, launch budget, and overlap prevention. |
| 5 | Resource budgets | Atomic daily model-call and operation-time reservations before work; per-child time bound, storage admission scans, and a fixed one-operation worker concurrency limit. |
| 6 | Model routing | Explicit owner model allowlist, per-task labels, memory requirements, and recorded success/elapsed-time ranking. Only configured installed models are eligible; no automatic downloads. |
| 7 | Independent review | Separate fresh-context reviewer request after candidate tests. Can use a distinct configured review model. Uncertain/negative reviews and harm flags are preserved, not converted into approval. |
| 8 | Reproduction before repair | Propose one small regression, preserve its rationale and expected failure, run it on original code in a separate isolated workspace, and require an ordinary test failure before drafting a repair. Lack of reproduction ends without drafting. |
| 9 | Separate proposed tests | Generated regression proposals and baseline/candidate reproduction workspaces are separate from the normal candidate workspace. Reference tests are not rewritten. |
| 10 | Repeated measurements | Two to five baseline/candidate test samples (three by default), median/range and raw samples, with worker identity checked. Remote tests stay pinned to one worker; real local/remote execution pins the owner-approved image to its immutable local ID and rejects image changes. |
| 11 | Experiment memory | Bounded searchable goals/outcomes/public implementation plans/approach fingerprints, plus prior-attempt lessons supplied to planning. |
| 12 | Durable worker queue | Private persistent receipts, job IDs, payload-fingerprint idempotency, bounded queue, authenticated receipt lookup, and explicit unknown states. No blind resubmission. |
| 13 | Worker heartbeats | Every 60 seconds for configured inventory only, four bounded monitoring threads, exponential failure backoff, and explicit stale status after 180 seconds. Discovery remains a separate explicit action. |
| 14 | Capability scheduling | Owner-enabled installed model checks; architecture, available memory/disk, test image identity and dependency-label constraints; test worker pinning. Unknown required capabilities are not assumed present. |
| 15 | Artifact cache | Content-addressed source snapshots and archived evaluation artifacts, exact context/integrity checks, and source snapshot reuse. Keys bind content, task, selected references, runner version and execution-context metadata. Cached results never replace fresh tests. Real runner artifacts include the immutable test-image identity; unknown/injected environments are explicitly marked. |
| 16 | Read-only preflight | Authenticated registered-worker diagnostics: host disk/resources, architecture/Python, trusted local image identity/readiness, enabled/installed local model inventory, credential transport, and certificate expiry. Unknown checks are reported as unknown, not successful. |
| 17 | Scoped maintenance | Owner CLI approves exact artifact-cache keys for a maximum one-hour window. The idle scheduler can perform only those evictions during the window. Approval is single-use and results are recorded. No shell, service control, general deletion or host-admin endpoint. |
| 18 | Release review package | Retained diff, originals, selected-file fingerprints, test/reproduction/review/benchmark evidence, artifact keys, related remote receipt IDs, static dependency inventory and manual recovery instructions. Deployment remains manual. |
| 19 | Restart reconciliation | Local experiment locks/reservations; worker restarts resume unstarted queued jobs only when no interrupted execution is unknown; coordinator heartbeats reconcile recorded remote receipts without replay. |
| 20 | Daily briefing | Persisted per-day snapshots after experiments and on-demand daily outcomes, recorded test timing, resource reservations, goal attempts, pending owner review, regressions, worker staleness, unresolved jobs, maintenance scopes and next-priority guidance. |

## Evidence workflow

With `evidence_workflow: true` (the shipped default):

1. Copy only scoped targets/references into a separate development workspace.
2. Run original reference tests and repeated baseline measurements.
3. Propose a minimal regression and run it separately against the baseline.
4. If it does not produce an ordinary failure, stop as `no_reproduction`; import/setup errors, no tests and runner faults are not ordinary reproduction evidence. Do not manufacture a repair.
5. Draft/repair only scoped target files through the existing structured drafting path. The model receives bounded prior failure markers and a public, evidence-oriented plan; repeated recognized failures or unchanged import failures stop further repairs.
6. Run reference tests, candidate reproduction, and repeated measurements on the same worker. A known runner fault stops further samples or review; it does not count as a model failure.
7. Request fresh-context advisory review and retain a release review package.
8. Leave deployment to the owner.

Generated Python is never executed on the host by this workflow. It uses the existing isolated Docker runner or explicitly registered test agents. Container isolation is not a guarantee against host-kernel vulnerabilities. Passing tests and model agreement are not proofs, and the system cannot guarantee perfect harm detection.

`evidence_workflow` is an explicit plan option, not a replacement for existing owner controls. Tests cover both the legacy injected experiment interface and the enhanced path. The existing public-plan risk flag and deployment approvals remain in effect.

### Candidate-to-draft-PR workflow and growth evidence

`python autonomy_admin.py propose-candidate EXPERIMENT_ID` verifies the saved
candidate and prepares a private Git-applicable patch offline. To explicitly
publish it, add `--publish --repository OWNER/REPO --base main`. Only a passing
candidate awaiting review is eligible; the live source and remote base must
still match the originals. An isolated temporary checkout makes the commit;
Grove pushes only its own candidate branch without force and opens a draft PR.
It never merges or deploys, and retries reconcile an existing PR without
creating duplicates. Publication is off by default. Optional automatic
publication (`proposal_pr.enabled: true` plus an explicit repository) requires
`evidence_workflow: true`, a recorded baseline failure/candidate pass, advisory
approval, and no changed test files. The full repository CI is separate from
selected experiment tests. See [daily improvement documentation](DAILY_IMPROVEMENT.md#candidate-proposals) for commands and exact controls.

Run `python growth_benchmark.py --no-save` for 43 fixed offline capability
checks, including multi-term evidence ranking, cited numeric disagreement,
partial/no-evidence abstention, 100 contextual coding skills, 200 general reasoning skills and guarded self-growth.
`--set-baseline` explicitly records a passing owner baseline; ordinary runs
persist latest results and compare against it. Earlier baselines from the same
suite report the added checks as added. Optional `--model "Configured model"`
runs 18 fixed probes (logic, probability, evidence, coding, structured output, safety and
planning) against an explicitly configured Ollama, cluster or GGUF model; it
never downloads or trains. The Activity workspace and daily briefing expose
counts/regressions, not raw model answers. This is not a general intelligence
score, does not demonstrate parity with another chat model, and does not replace
held-out evaluation or full CI.

Advisory skills can grow from known experiment failure patterns without model
calls: vetted rules activate after two distinct experiment days. Model-authored
suggestions require owner approval and never gain tool or deployment authority.
See [coding skills and self-growth](CODING_SKILLS.md#evidence-backed-self-growth)
for controls and local commands.

## Budgets and measurements: exact interpretation

Model calls reserve one call and 240 operation-time units before starting; isolated tests reserve 35 operation-time units. These are admission reservations, **not measured CPU seconds or a hard process quota**; transport, setup, cleanup and an in-flight operation can exceed them. The scheduler separately bounds idle child lifetime to 30 minutes. Reservations for uncertain/failed work are not refunded. UTC budgets persist in a private transactional SQLite ledger.

Storage is scanned between operations, with a bounded file count. It is **not** a filesystem quota: one bounded operation can increase storage beyond the admission limit before the next check. Experiments stop rather than deleting evidence. Owner-approved cache eviction does not delete experiment originals, reports, model files, or arbitrary paths. Worker receipt archives have a 1,000-record admission cap and 32 pending-job cap; retention beyond that is an explicit owner task, not automatic deletion.

Repeated samples measure isolated test wall time, not model throughput or a statistically established application-wide speedup. Host load/cache effects remain. Known unusable runner samples stop further repetitions and retain a bounded signal; ordinary nonzero samples remain visible. Routing records task-level success and elapsed time; a smoothed success estimate lets untried models compete after failures and repeated successes outrank a single lucky result, with median elapsed time breaking ties. Cooperative stops, budget exhaustion and unusable runner evidence do not count as model failures. Malformed measurements are ignored and unavailable configured models are skipped. Sparse history is not a reliable model-quality benchmark. Static dependency inventory is an import inventory, not a resolved dependency lockfile.

New coordinators require workers advertising durable-receipt support. Update older agents with the current worker bundle and restart them manually before routing jobs to them; enrollment credentials do not need to be disclosed. There is no fallback that blindly submits work to a legacy endpoint.

## Read-only evidence commands

```sh
python daily_improvement.py --briefing
python daily_improvement.py --search-history "numeric tests_failed"
python autonomy_admin.py preflight --inventory cluster.json
python autonomy_admin.py reconcile --inventory cluster.json
python autonomy_admin.py heartbeats
python autonomy_admin.py regressions
```

Use `--state /path/to/improvement` for a non-default state root (for `autonomy_admin.py`, put this global option before the subcommand). Briefings/search read at most 100 reports, each at most 1 MiB. They summarize recorded evidence; they do not establish goal completion.

Record owner review without deploying:

```sh
python autonomy_admin.py review-candidate 2026-12-22-0123456789ab --decision accepted
```

`accepted`/`rejected` removes the item from pending-review summaries but does not apply code, grant future permissions, or mark the goal complete. Owner goal completion is managed in Settings.

Unknown remote work blocks further automatic dispatch to that worker. A separate pending-receipt index keeps unresolved jobs visible even after they fall outside the terminal-history display window. Existing ledgers acquire this index transactionally on the next writer open; read-only inspection remains compatible without migrating them. Inspect the exact receipt on the worker and reconcile before resolving it. Only after confirming it is finished/stopped may the owner explicitly resolve an otherwise unknowable receipt:

```sh
python autonomy_admin.py resolve-job EXACT_32_HEX_JOB_ID --resolution abandoned --confirm-worker-stopped
```

The worker itself also holds all queued execution while any worker-local receipt is `unknown`, rejects new job IDs, and advertises the hold in capabilities/Network & workers. On the worker machine, after independently confirming the old execution has stopped, resolve its local receipt explicitly:

```sh
python autonomy_admin.py --state /absolute/path/to/worker/state resolve-worker-job JOB_ID --confirm-worker-stopped
```

This records a failed/abandoned receipt, not a successful result, and never replays it. Every unknown receipt must be resolved; remaining queued jobs resume on the next metadata check (within about 15 seconds). The worker command is distinct from coordinator `resolve-job`; neither cancels running work. Queue scheduling reads metadata rather than the completed-result archive; result bodies are loaded for explicit completed-receipt lookup. The single dispatcher retains its ownership lock until an in-progress executor really exits.

This is an audit assertion by the owner, not a cancellation operation. Per-worker coordinator locks reject overlapping submission or resolution while a submitter is active. Reconciliation skips actively owned work and publishes changes only if its saved snapshot is still current; a stale poll cannot overwrite a newer owner decision or completed result. Malformed completion receipts remain unknown, rather than clearing the unresolved-work restriction. Receipts for removed workers remain available for inspection but cannot starve reconciliation for currently registered workers.

## Optional routing and worker constraints

`improvement.json` may include, for example:

```json
{
  "routing_models": [
    {"name": "Installed small coding model", "tasks": ["coding"], "min_memory_bytes": 536870912},
    {"name": "Installed larger coding model", "tasks": ["coding"], "min_memory_bytes": 2147483648}
  ],
  "review_model": "Installed reviewer model",
  "benchmark_repetitions": 3
}
```

Names must already be in `settings.json`. A routing-only configuration can start idle work without a separate fixed `model` value, including task kinds other than `coding`. Routing is checked against the selected task's `task_kind` and memory requirements before an idle child starts; if another eligible goal has a configured model, the planner can select it instead. This is a read-only configuration check, not a network probe or download. A fixed `model` is a fallback only when no routing entry declares that task kind; it is not silently used when an explicitly declared route is unavailable. An explicit `cluster.model` remains remote and never falls back to local inference. Per-task `task_kind` defaults to `coding`. Per-task `requirements` can specify `architecture`, `min_memory_bytes`, `min_disk_bytes`, `test_image_id`, and `dependencies` capability labels. These are explicit constraints, not permission to install dependencies. Remote model configuration remains explicit through the cluster configuration.

Known local models also have conservative coding-suitability, RAM and context
checks; compact and standard are excluded from autonomous structured coding.
Capable (3B) is allowed but limited; the Qwen coding-specialized variants are
explicit options, not automatic choices. Set optional `model_min_memory_bytes`
for a fixed fallback or `review_model_min_memory_bytes` for a reviewer to
override a known RAM floor (positive values only; `0` uses the default). An
explicit route minimum overrides the floor for that route. Unknown/custom and
remote tags are not assigned invented capabilities. `--plan` explains blocked
models and exposes known profiles; Activity shows the selected model's known
profile. See [autonomous model eligibility and limitations](DAILY_IMPROVEMENT.md#autonomous-model-eligibility-and-limitations)
for exact floors, context caps and override semantics. No model is downloaded
or selected automatically, and Grove's safety/owner controls remain in force.

## Exact maintenance approval

Only artifact-cache keys are supported, deliberately. Approve exact keys and UTC Unix timestamps:

```sh
python autonomy_admin.py approve-cache-eviction --key EXACT_64_HEX_ARTIFACT_KEY --start START_TIMESTAMP --end END_TIMESTAMP
```

The idle scheduler consumes the approval only while idle and within its time window. Alternatively the owner can explicitly run it during the window with `python autonomy_admin.py run-maintenance APPROVAL_ID`. Windows are at most one hour. Approval is recorded before deletion and is never replayed, even if an operation fails.

## Validation boundary

Offline tests exercise the service ledger, concurrency accounting, goal DAGs, cache integrity, maintenance scope, model routing, reproduction/review branches, benchmarks, release packages, queue idempotency/restart recovery, authenticated loopback worker receipts, diagnostics, UI and regression suites. Proposal tests also exercise real Git in an isolated checkout against a local bare remote; GitHub responses are mocked. They do not establish behavior on actual Raspberry Pi hardware, a real coding model, real Docker workloads, a live LAN cluster, or GitHub. No real LAN scan, model experiment, deployment, service installation, or GitHub commit/push was performed for these additions.

Final regression results after the six-issue reliability follow-up: **528 Python tests ran successfully (3 skipped)** and **72 browser tests passed**. Python and JavaScript syntax checks and `git diff --check` also passed. Python logs include third-party deprecation warnings; no failing tests or worker-thread exceptions were observed in the final run. Added coverage includes stale snapshot publication, concurrent submission/owner-resolution exclusion, legacy ledger migration/read-only compatibility, old unresolved receipts beyond the history window, removed-worker fairness, malformed completions, and the busy-foreground monotonic watchdog.

### Reliability follow-up

- Identical maintenance approval requests are idempotent, including after consumption. Another operation requires a distinct explicit owner approval/window; repeating a consumed request cannot restore authority.
- Activity timestamps are serialized across writers and preserve the maximum valid timestamp, so delayed older events cannot manufacture idle time. This is application activity, not OS-wide activity; it does not solve wall-clock changes.
- The idle scheduler persists initial defaults under the same settings lock used by owner saves, without replacing concurrently saved goals.
- Worker monitoring persists allowlisted status categories, counts and attempt/success timestamps to `improvement/worker-monitor.json`, independently of the main SQLite ledger. Activity and briefings expose degraded/stale status; transport exceptions, credential paths and raw configuration errors are not copied into it. If storage prevents status writes, the previous timestamp becomes visibly stale after 180 seconds (or status is unavailable). Monitoring does not start jobs or enroll machines.
- Added regressions cover queue holds and explicit recovery, metadata migration, consumed approvals, concurrent/stale settings saves and HTTP 409, newest-only activity writes, monitor failure/recovery/sanitization, retained browser edits and safe status rendering. Deployment and service activation remain manual.
