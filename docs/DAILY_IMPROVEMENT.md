# Daily development-only improvement loop

Grove can run one unattended development experiment per UTC day. It **never
updates the running Grove, restarts the dashboard, merges, or deploys a candidate**.
By default it also never commits, pushes, creates a branch, or opens a PR. An
owner can prepare a patch offline or explicitly opt in to a draft-only GitHub PR;
see [Candidate proposals](#candidate-proposals). Deployment requires human
review. The loop does not download models, tools or dependencies.

See [Bounded autonomy: 20 improvements](BOUNDED_AUTONOMY.md) for matching
checkpoint resume, explicit flaky/held-out evidence, owner task types, budgets,
acceptance checks and offline diagnostics.

## Setup on the Grove host

1. Install/select a coding-capable Ollama or GGUF chat model using the existing
   Grove setup/configuration. Set `model` in `improvement.json` to its exact
   configured display name. The default is deliberately `null`: the repository
   cannot assume a coding model is installed. Dashboard-installed supported
   models are recognized from `grove-data/chat-model.json` too.
2. Configure a trusted, already-local Docker test image, using the existing
   `GROVE_CODE_TEST_IMAGE` mechanism in README. The image needs Python and any
   dependencies required by the selected tests. No image is pulled by the loop.
3. From the checkout, try a single run:

   ```sh
   GROVE_CODE_TEST_IMAGE=grove-python-tests:local .venv/bin/python daily_improvement.py
   ```

4. Install/enable the daily user timer on that same machine:

   ```sh
   GROVE_CODE_TEST_IMAGE=grove-python-tests:local .venv/bin/python daily_improvement.py --install-timer
   systemctl --user list-timers grove-improvement.timer
   ```

The installer records the image setting in the service. Reinstall the timer
if the checkout/interpreter/configuration path or image setting changes. Other
custom service environment variables require a normal systemd user override.
It validates model configuration and local Docker availability before enabling
anything; model inference and image availability are exercised by a real run.
The installer requires a Linux systemd **user** manager; it does not use sudo.
To run while logged out, configure user lingering through your host's normal
administration process. An asleep/offline host cannot execute work until awake.

Schedule: midnight **UTC**, plus up to ten minutes of randomized delay.
`Persistent=true` catches up a missed timer when the user manager starts. The
service has a 45-minute total timeout and reduced CPU priority. A filesystem
lock prevents overlapping runs and the latest UTC date prevents duplicate runs.
A failed/no-change run also counts for that day; next attempt is tomorrow.

## Autonomous model eligibility and limitations

The shipped `model` is `null`. Grove never downloads or selects a model for
an autonomous run automatically. Set `model` to the exact display name of an
already-installed coding model in `settings.json`, or explicitly configure
`routing_models` for task kinds. Dashboard-managed names are recognized after
successful setup; owner-defined aliases to exact known Ollama tags receive the
same guidance. The following are conservative **local admission defaults**, not
benchmarks, an OOM guarantee, or proof of quality:

| Known Ollama tag | Available RAM floor | Context cap | Autonomous structured coding |
|---|---:|---:|---|
| `qwen2.5:0.5b` (compact) | 1,200 MiB | 32,768 | Excluded: too limited |
| `qwen2.5:1.5b` (standard) | 3,000 MiB | 32,768 | Excluded: too limited |
| `qwen2.5:3b` (capable) | 4 GiB | 32,768 | Allowed but limited; prefer a stronger model for complex work |
| `qwen2.5:7b` (advanced) | 8 GiB | 32,768 | General coding |
| `qwen2.5:14b` (large) | 16 GiB | 32,768 | General coding |
| `dolphin3:8b` | 8 GiB | 131,072 | General coding; owner-steerable, not weight-level abliterated |
| `huihui_ai/qwen2.5-coder-abliterate:7b` | 8 GiB | 32,768 | Coding-specialized; third-party abliterated |
| `huihui_ai/qwen2.5-coder-abliterate:14b` | 16 GiB | 32,768 | Coding-specialized; third-party abliterated |
| `huihui_ai/qwen3-coder-abliterated:30b` | 24 GiB | 262,144 | Coding-specialized; third-party abliterated; 30.5B total / 3.3B active |

For known tags, Grove checks the configured `settings.json` `ollama_context`
(default `8192`) against the tag's context cap. The floor is compared to the
lower of host-reported available RAM and readable cgroup headroom when known;
missing/unreadable memory fails closed when a floor or explicit minimum exists.
Context, quantization, runtime, concurrent processes and GPU/CPU offload affect
actual memory and speed. Disk space, including an external drive, does not
increase RAM. These checks do not reserve RAM or guarantee a model will load.

An explicit positive `model_min_memory_bytes` (fixed fallback),
`review_model_min_memory_bytes` (reviewer), or route `min_memory_bytes`
overrides the catalog RAM floor for that model; `0` or omission uses the known
floor. Use an override only when you understand your host/offload; an explicit
minimum still requires a measurable host snapshot. It never overrides known
suitability or context limits. Unknown/custom Ollama tags, GGUF and `cluster:`
aliases have no inferred catalog capability or RAM/context defaults; an explicit
minimum for a configured alias still checks the coordinator's snapshot. An
explicit `cluster.model` uses the registered worker and never falls back to
local inference; local RAM/context defaults are not applied to that remote tag.

Routing selects among eligible **explicitly configured** models for the task
kind; recorded success/elapsed time break ties as before. An unavailable
explicit route never silently falls back to `model` for that kind; a fixed
model is used only when no route declares the kind. `--plan` reports each
blocked task and known model profiles without starting Ollama or Docker. If
nothing is configured, it reports setup guidance rather than selecting a model.
The Activity model line reports a known profile for the actual selected model.
Model-written public-plan `limitations` are separate: they are advisory and
unverified, not these host-side checks. Grove's owner controls, review gates and
manual deployment remain authoritative; abliterated does not mean zero
refusals or safe output.

## What a run does

- Selects a task from the configured backlog using host capacity and previous
  experiment evidence (or UTC-date rotation with the autonomous planner disabled).
  Explicit routing models are checked for the selected task kind and memory
  requirements; an unavailable declared route does not silently use a fixed
  local model. The planner can choose another eligible goal instead. Idle work
  also checks the configured local image or explicit worker inventory read-only
  before consuming a launch; it never downloads an image or contacts workers
  during that check.
- Copies only selected target/reference files from the current source into a
  fresh private `grove-data/improvement/DATE-ID/workspace` directory. It includes
  current uncommitted content; it does not change Git state.
- Tests the copied baseline using the existing isolated Docker runner. It
  distinguishes ordinary test failures from no discovered tests, runner errors,
  timeouts and invalid exit evidence; unusable baseline evidence stops before
  drafting. No model failure is recorded for a runner or resource failure.
- Sends the task goal, selected file contents and bounded baseline/prior evidence
  to the configured local model, using Grove's existing structured code-drafting
  API. It asks for a public implementation plan that separates hypotheses from
  observed results; no hidden model reasoning is collected. The fixed
  [Grove coding skills](CODING_SKILLS.md#grove-native-coding-skills) provide
  advisory scope, debugging, test-first and verification guidance; they do not
  grant tools or override owner controls.
- Validates the returned files, applies changes in that development copy only,
  then runs the same test discovery again. Host-side code never executes model
  output. Existing container restrictions remain in effect.
- Saves `changes.diff`, `report.json`, and the candidate workspace. The summary
  `grove-data/improvement/latest.json` points to the latest result.

The example tasks cover numerical arithmetic, memory and lookup handling with
small standalone reference tests. Configure additional tasks to cover other areas. Each task has a `goal`,
1–8 `targets` and up to 8 `references`. Include the tests **and all local modules
needed by them** in those selected files. The existing 16 KiB drafting-context
and container snapshot limits apply. This is not a full checkout test runner:
Grove has more files than the existing bounded Docker runner supports.

Results include `awaiting_review`, `tests_failed`, `no_change`, `error`,
`no_tests`, `runner_error`, and `incomplete_evidence`. A runner failure is not
reported as a code regression or a failed model evaluation; explicit
`no_reproduction` means the proposed regression did not provide an ordinary
baseline failure. Passing tests are not evidence of general improvement: the
model may change selected tests, coverage may be incomplete, and
performance/accuracy can regress elsewhere.
Always inspect the entire diff and run the complete supported suites before
approving deployment. New experiments start from current source, not yesterday's
unapproved candidate. Reports flag selected source files that changed during a
run; review against the current source, not merely the copied baseline.

## Candidate proposals

A passing `awaiting_review` experiment can be prepared offline. Use the exact
`experiment_id` shown in `latest.json` or Activity. The command verifies the
saved originals, candidate workspace, patch and live source, then writes a
private Git-applicable patch and a local receipt. It does not invoke Git or
change the checkout:

```sh
python autonomy_admin.py propose-candidate 2026-12-22-0123456789ab
```

To explicitly publish that candidate as a **draft** GitHub pull request:

```sh
python autonomy_admin.py propose-candidate 2026-12-22-0123456789ab \
  --publish --repository OWNER/REPO --base main
```

The owner must have Git and authenticated GitHub CLI (`gh`) available and an
`origin` pointing to the explicitly named GitHub repository. Grove clones and
commits in an isolated temporary checkout, verifies that the remote base still
matches the candidate originals, and pushes only `grove/improvement-<ID>`
without force. It never changes the live checkout, merges, deploys, or overwrites
a different remote branch. Retries reconcile an existing open PR; pause blocks
new publication steps. The PR description contains only evidence status and
fingerprints, not private prompts or model reasoning. GitHub CI is separate
from the selected tests. Inspect the full diff and CI before owner approval.

Automatic publication is **off by default**. To opt in, set this in
`improvement.json`:

```json
{
  "evidence_workflow": true,
  "proposal_pr": {"enabled": true, "repository": "OWNER/REPO", "base": "main"}
}
```

Automatic publication additionally requires a recorded baseline regression that
fails, a candidate reproduction that passes, an advisory approval without an
owner-permission flag, and no changed test files. A publication failure does
not erase a passing candidate; use the owner CLI to retry after inspecting it.
The Activity workspace and daily briefing show public proposal state and link.

## Growth benchmark

Run the deterministic suite offline; it needs no model, network or Docker:

```sh
python growth_benchmark.py --no-save
python growth_benchmark.py --set-baseline
python growth_benchmark.py
```

It currently covers 43 fixed tools, chat routing, history isolation, coding
boundaries, contextual coding and general reasoning skills, guarded self-growth, logic and retrieval cases.
The suite is versioned `grove-growth-v1`; earlier baselines show added checks
as added. Passing it is not a model-quality score. The first command is read-only. The
second explicitly sets a passing owner baseline; the third records latest
results and compares against that baseline. A failing run never replaces the
baseline; it still records the latest result and reports regressions. Use
`--output /path/report.json` for a copy or `--state /path/improvement` for a
non-default ledger. The GitHub test workflow runs this suite without saving.

Optional fixed model probes are separate, opt-in and do not download or train:

```sh
python growth_benchmark.py --model "Configured model" --set-baseline
```

Use an exact installed Ollama, cluster or GGUF chat model name from settings.
The 18 prompts are fixed and cover arithmetic, logic, probability, evidence, coding,
structured output, safety and planning. Model output is bounded and is not a
general intelligence score or evidence of parity with another chat model. Each
model has a separate baseline and latest record. The Activity workspace and
daily briefing expose counts and regressions, not raw model answers. No real
model inference is required for the offline suite.

## Advisory skill self-growth

The experiment loop automatically records known failure patterns and can activate
vetted advisory skills after two distinct experiment days. It never records
prompts or raw output in the skill ledger. After a rule is newly promoted, the
configured model may suggest one new advisory skill; that suggestion stays
pending until owner approval. This model call is bounded and uses the existing
budget/checkpoints. Set `skill_growth: false` to disable evidence learning and
active learned guidance, or `skill_suggestions: false` to disable only automatic
model suggestions. Both default to enabled. Manage or explicitly suggest skills
in **Activity → Grove skills & self-growth** or with `autonomy_admin.py skills`,
`review-skill`, and `suggest-skill`. See [skills and owner controls](CODING_SKILLS.md#evidence-backed-self-growth).

## Review and operations

```sh
cat grove-data/improvement/latest.json
journalctl --user -u grove-improvement.service
systemctl --user disable --now grove-improvement.timer
systemctl --user stop grove-improvement.service
```

Disabling the timer does not stop an already-running service; use both commands
when stopping all activity. Killing a run can leave a `running` report. Inspect
its workspace/log; a subsequent invocation can recover it under the run lock. No automatic deployment
or automatic deletion is performed. Archive/remove old experiment directories
while no experiment is running to manage disk usage; reports can contain source
code and model output and should be kept private. Files under `grove-data/` are
ignored by Git and are not part of workspace backups.

No real model experiment, Docker execution or systemd activation is claimed by
unit tests: tests use injected fake model and runner functions. Validate those
integrations on the actual Grove host before relying on the daily schedule.

## Host-aware autonomous planning

With `autonomous_planner: true` (the shipped configuration), task selection is
no longer a fixed date rotation. The runner measures available logical CPUs
(respecting affinity/cgroup quotas), host-reported available memory, load and
free disk. This is a capacity snapshot, not a reserved resource allocation;
readable cgroup memory limits are incorporated when available.

The planner maintains `backlog.json` and reads up to 100 recent experiment
reports. It prioritizes untried tasks, changed source and previously failing
baselines. Repeated unsuccessful investigations and existing review candidates
receive lower priority. On hosts reporting less than 2 GiB available RAM it
prefers smaller selected file sets. Scores are scheduling heuristics, not proof
that a task is feasible or that an improvement exists. The once-daily schedule,
reduced CPU priority, bounded existing runner and service timeout still apply.
It does not pause interactively running requests or reserve RAM for them.

Each report records task identity, source digest, host snapshot, selection
reasons and bounded lessons from prior attempts. Previous errors, candidate
failure markers and approach fingerprints are supplied to drafting as data,
helping avoid repeated mistakes. Older reports can contribute classified test
signals when their raw exit status is available. Optional per-task `feedback`
(up to 1500 characters) supplies owner observations
and raises the priority of that task. Changing a task/feedback creates a fresh
task identity; experiment files are retained for human review, not erased.

The default backlog now covers numeric arithmetic, conversation history/context
budgeting, and offline internet-lookup handling. Each task drafts implementation
files only, with an **unchanged reference test suite**. Dependencies needed by
those selected tests are included explicitly. The model cannot modify reference
files through the structured drafting API. This makes the shipped baseline and
candidate correctness comparison independent of model-written assertions.
Custom tasks may still select test files as targets; reports identify that case
and warn that the comparison is not independent.

Baseline and candidate outcomes and elapsed times are compared explicitly. If
both pass, the report says **no correctness improvement has been established**.
A single faster run is labelled a noisy sample, not a performance improvement.
No result is automatically deployed, and passing selected tests is not enough
to establish application-wide correctness.

Preview priorities or inspect results without a model or Docker:

```sh
.venv/bin/python daily_improvement.py --plan
.venv/bin/python daily_improvement.py --status
```

This is self-directed selection within a configured backlog, not unrestricted
invention of arbitrary tasks. It does not scan private conversations for goals,
install tools, grow model weights, choose arbitrary downloads, delete experiment
history, or expand its own authority. Broader domains require adding self-contained
tasks and meaningful reference tests. Periodic review/archiving of accumulated
experiment storage remains necessary; disk use is observed but not automatically
pruned. These limits keep the behavior consistent with manual deployment and
existing download/execution permissions.

## Test-driven repair and restart recovery

The shipped configuration now sets `max_attempts: 2`: one draft and, if its
candidate tests fail, one automatic repair. Configure 1–3 total attempts per
experiment. This bounds model/test work on a small host; it does not change the
daily schedule or deployment approval. Passing candidates stop immediately.
Unchanged repairs stop without rerunning identical tests. Repair errors and
exhausted attempts are reported, not deployed or described as improvements.

Repair drafting receives the current candidate, its failing test output and
bounded failure markers from earlier attempts, while the baseline and selected
reference files stay unchanged. If two candidate attempts produce the same
recognized failure, or the same import failure remains from the baseline, Grove
stops rather than spending another repair on that approach. Generic failures
without recognizable markers can still receive bounded repairs. Runner faults,
no discovered tests and invalid statuses never trigger model repair. Each
completed attempt's result and elapsed time are persisted to the experiment
report.
`changes.diff` always compares the final development contents with the original
copied source, not merely the previous repair. Reverting entirely to the
baseline is `no_change`. The final comparison uses the last tested candidate;
`candidate_total_seconds` includes all completed candidate test attempts, not
model generation time. No code generated by these attempts executes on the host.

A stale `running` latest report can recover on the same UTC day after the
exclusive experiment lock becomes available. The old workspace is retained and
its matching report marked `interrupted`; ordinary manual runs start fresh from
current source. Use `--resume-experiment [ID]` to continue matching completed
stages, or `--fresh` to explicitly bypass the daily gate. Idle runs resume
matching checkpoints by default (`resume_checkpoints: false` disables this).
A malformed latest summary no longer permanently blocks the runner. Normal
completed/error/no-change daily runs still count for that day. An idle run that
yielded to dashboard activity, disabled settings or unconfirmed inactivity is
`yielded`, not an owner pause or a failed model evaluation. It retains evidence
and does not block a fresh manual invocation on that same UTC day. If a run was
killed during an external tool operation, inspect logs and the checkpoint;
unknown in-flight work is never replayed automatically.

Memory capacity now incorporates readable cgroup v2 (`memory.max/current`) or
v1 limits/usage in addition to host `/proc/meminfo`. The lower available value
is used for ranking. Missing/unlimited cgroup values fall back to the host
snapshot. This is not a memory reservation or proof of model fit, and unusual
nested/container cgroup mounts may expose incomplete limits.

## Activity workspace

Open **Activity** in the dashboard header to follow the latest autonomous run.
The read-only timeline shows task-selection summaries, selected source retrieval,
model drafting, development file changes, Docker test invocations/output, repair
attempts and completion. Expand **Command & output** to see the actual recorded
process arguments and bounded output; it is not a host terminal. No private
internal model reasoning is collected or displayed. The panel currently covers
the autonomous experiment runner, not all chat, training or retrieval operations.

The panel polls the authenticated `/activity` endpoint every 2.5 seconds only
while open, visible and following live updates. It stops polling when closed;
manual refresh and pause are available. Failed refreshes label the old display
as potentially stale. Output is rendered as text, not executable HTML.

Activity is host-wide local administration data, not per-chat-session history.
It may include selected source paths, test output and workspace locations. Shared
preview returns only a disabled notice and never reads local experiment reports.
The standard dashboard reads `grove-data/improvement/latest.json`; a custom CLI
`--state` directory is not automatically connected to this panel. Reports without
events (from older runner versions) display their summary without inventing a
historical timeline. Restart Grove and reload the browser after updating assets.

### Live progress explanations

Activity now includes **What Grove is doing and why**, with Doing, Why, Evidence,
Uncertainty and Next fields. Each recorded timeline step also has an expandable
progress summary. These explanations are deterministic summaries of the actual
runner phase, selection evidence, process exit status and completion state—not
private model deliberation or a reconstructed thought transcript. They do not
require additional model calls. A running model call shows the recorded drafting
phase; token-by-token generation and internal reasoning are not streamed.

Nonzero test exits explicitly allow for environment/runner errors rather than
inventing a code diagnosis. The Evaluation section also shows the recorded
next-action decision and baseline/candidate signal when available (for example,
`stop · candidate runner error`). A known runner fault is not a code diagnosis;
passing selected tests is not presented as proof of improvement. Reports saved
before decisions were added do not fabricate a historical decision. Reports
saved before summaries were added show a clear unavailable
message rather than fabricated explanations. Existing authenticated local-only
activity access, bounded text rendering and preview restrictions are unchanged.

## Owner-first autonomous controls

The Activity workspace now provides **Pause autonomous work**, **Allow autonomous
work**, and an owner direction field. Controls are processed without acquiring the
interactive model lock, so an occupied chat assistant does not block saving them.
They are host-wide local controls, not private per-chat-session preferences; shared
preview cannot use them. The standard dashboard controls the standard improvement
state directory. For custom state paths use the CLI with the same `--state`.

```sh
.venv/bin/python daily_improvement.py --pause
.venv/bin/python daily_improvement.py --instruction "Focus on failed tests; avoid cosmetic changes."
.venv/bin/python daily_improvement.py --resume
```

Owner state is persisted separately from model-generated candidate files. The
runner checks pause before starting an experiment, at action boundaries and
between file publications. After a pause it starts no more autonomous work once
it reaches a checkpoint. An in-flight model call, test process or publication may
finish first: this is cooperative pause, **not an emergency process kill**. For an
immediate scheduler/service stop use the systemd stop commands above. Neither
pause mechanism controls arbitrary software outside Grove.

Allow/resume does not itself invoke a model or start a run. A paused experiment
can start fresh on that same UTC day after explicit resume; use
`--resume-experiment [ID]` to continue matching completed stages instead. The
next invocation still uses existing task scope, runner restrictions and manual
deployment. Unknown in-flight work requires owner inspection.
Unreadable owner-control state pauses new autonomous work until explicitly reset;
Activity identifies it separately from an owner pause. Automatic idle yields are
also distinct: their reports include the reason, and older ambiguous reports are
labelled `idle_conditions` in views without rewriting their original evidence.
Owner directions are supplied to the next drafting/repair request; they are not
shell commands, are not executed on the host, and do not grant new permissions.
Existing model requests cannot be retroactively changed by a later direction.

These controls enforce specific host-side behavior, not a guarantee that a model
will understand or comply with every natural-language request. No instruction can
make unrestricted self-modifying software provably incapable of going rogue.
Live deployment remains human-approved, and the model cannot edit the running
controller through its separate development candidate workspace.
