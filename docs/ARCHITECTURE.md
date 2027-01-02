# Contributor map

## Supported entry points

- `pi_ai.py`: independent command classifier (standard library only), optional
  GGUF chat and image backends. Command classification does not execute labels.
- `dashboard.py`: local HTTP UI (`dashboard.html`), loopback-only by default.
  `--preview` is shared access, requires a token and HTTPS at the proxy, and
  disables sensitive local features. Workspace names are not authentication.
- `assistant.py`: common CLI/dashboard routing and resident model lifecycle.
- `install.sh`: Linux/Pi deployment, native builds, optional user services.
- `voice_service.py`: optional hardware/voice service; see README setup.

## Frontend organization

- `dashboard.html` owns semantic markup, dialogs and templates.
- `web/dashboard.css` owns shared/responsive presentation.
- `web/shared.js` owns DOM, JSON API and file-download primitives.
- `web/dashboard.js` owns chat, documents, training/model controls and scheduling.
- `web/workspace.js` owns workspace records, reminders and device charts.
- `web/coding.js` and `web/writing.js` own the respective authoring tools;
  `web/writing_recovery.js` owns optional browser-local draft recovery.
- `web/bootstrap.js` initializes workspace selection and starts recovery/requests
  only after the other feature scripts are ready.
- `dashboard_assets.py` owns the asset allowlist and canonical script order.
- `web/navigation.js` owns section shortcuts and focus behavior.
- `static_page.py` handles cached identity/gzip representations and revalidation
  for the page and explicitly allowlisted frontend assets.

Classic deferred scripts preserve shared globals for existing inline controls.
This separates presentation concerns without moving legacy numerical modules or
changing Python entry points. Coding actions are extracted into `dashboard_coding.py`; other feature handlers
and remaining training/document client logic are candidates for future incremental extraction. See
[`web/README.md`](../web/README.md) for ownership, serving and development rules.

## HTTP and coding application boundaries

`dashboard.py` owns authentication, request limits, lock selection, managed
runtime readiness, HTTP responses and error-to-status mapping.
`dashboard_coding.py` owns the allowlisted coding application actions with
explicit `req`, `code_workspace`, `bot` and `preview` dependencies. It returns
payloads or raises errors; it neither sends responses nor acquires locks. The
server still calls it under the existing assistant lock. Direct callers must
provide equivalent authorization/serialization; the function is not a public
unauthenticated endpoint. Preview/disabled workspace checks are retained there
as defense in depth, and unknown actions cannot fall through to discard.

`code_workspace.py` still owns path containment, session-bound proposal tokens,
stale-file validation and file publication. `code_runner.py` still owns test
execution boundaries. Extraction does not change proposal formats, review
requirements, runtime startup or file permissions. Focused handler tests run
without live models; existing workspace tests cover actual filesystem behavior.

## State and concurrency

`assistant_lock` serializes assistant requests and session mutations within one
server. `state_lock` protects Studio actions/status; neither is a cross-process
lock. `workspace.py` owns portable session records; `memory.py` owns history and
clearing; `icm_core.py` / `icm_memory.py` own the file-backed context memory
under `<data_root>/icm-memory/`, `icm_write.py` owns gated model writes,
`icm_ingest.py` owns database imports, and `icm_workspace.py` owns scaffolded
ICM stage workspaces. `books.py` owns extracted library text and derived indexes. SQLite
transactions serialize writes. `session_state.py` invalidates imports accepted
before a workspace clear, including across process restarts.

`studio.py` owns the resumable checkpoint and version metadata. A filesystem
training lock is inherited by `studio_train.py`. Failed startup restores previous
working files; this is not a power-loss transaction. Stop escalates from terminate
to kill with bounded waits. Profiles use atomic replacement; malformed files
are preserved and ignored with a warning so they can be repaired manually.

`book_jobs.py` starts durable jobs; `job_supervisor.py` owns cancellation and
wall-clock deadlines. Worker modules apply task-specific limits. Job directories
contain private metadata and have bounded record retention. `index_publication.py`
handles interrupted document publication. Clear is not secure disk erasure and
does not erase exported models, backups, or retained job records (README details).

Native downloads run conversion through `native_export.py`: one conversion per
server, 120 seconds wall time, 90 seconds CPU, 1 GiB address space and 512 MiB output.
Large models can exceed these limits and fail with an explicit error. Conversion
slots are process-local; do not run multiple dashboards as a shared resource pool.

`code_workspace.py` confines explicitly approved project reads/writes.
`code_runner.py` snapshots selected project files and runs tests in a restricted
local Docker image. Docker is defense in depth, not a hostile-code security proof.
`code_inspection.py` is bounded static inspection, not execution or decompilation.

## Models and repository layout

`tiny.py` trains/loads NumPy `.npz` models; `convert.py` exports native `.grove`
files; `grove.cpp`/`native.cpp` implement native inference; `worker.py` is the
framed resident-process client. Optional GGUF and Ollama backends are separate.
Imported documents do not retrain model weights.

Numbered root modules include both active routing components and historical
training/evaluation experiments. A number alone does **not** mean a file is dead:
check imports from `assistant.py` and other runtime modules before moving it.
`releases/` and the version sections of README document historical results.
The README retains its existing version history to preserve links; start with
its quick navigation rather than reading the release history as setup steps.

## Development and test tiers

Use Python 3.11 and a C++17 compiler (`build-essential` on Debian/Pi OS):

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python run_tests.py
```

`requirements.txt` is the common dashboard runtime dependency source used by
both development and deployment. Hardware/model packages remain optional;
install only the backends described in README. These are compatible ranges,
not a fully reproducible lockfile.

`run_tests.py` discovers `tests/test_*.py` automatically. Put new supported,
offline tests there. `tests/test_supported.py` adapts the legacy regression
modules (including v99); it is the single legacy-suite list. CI runs the same
command on Linux x86-64 and ARM64 with a 20-minute job deadline. Tests build
native binaries in temporary directories; no downloaded model is needed.

Unrestricted root discovery also finds experiments requiring datasets, optional
packages, models, or hardware. Run those explicitly after reading their inputs;
they are not the supported smoke tier. Mocked Docker tests run in the smoke
suite; real Docker, physical Pi peripherals and network model installation
still require environment-specific integration validation.

## Inference boundaries

`ollama88.py` defaults to 512 output tokens (explicit budgets are limited to
1–4096), caps each response at 1 MiB and enforces a 180-second total request
limit, including trickling responses. Failed requests do not append history.

Dashboard GGUF models, including the registered Qwen variants, load through
`gguf_worker.py`, never `llama_cpp` inside the HTTP process. The resident Linux
child has a 2 GiB address-space cap. Framed JSON RPC allows only tokenization,
completion, context/reset/evaluation and individual logit reads. Frames are
limited to 16 MiB; pipe writes and response reads each have a 120-second deadline
(including model startup). A timeout or crash disposes the child; the next
request reloads it. `GGUFWorker.cancel()` kills a pending call and forces reload.
It is a backend cancellation primitive, not a new dashboard cancellation button.
Linux parent-death signaling prevents orphaned inference when the server exits.
This is resource isolation, not a sandbox for untrusted native libraries/models.
Models exceeding the fixed address-space budget will fail to load; large-model
support requires deliberately revisiting the budget rather than silently risking
the dashboard. Offline tests use a fake engine in a real subprocess; real GGUF
quality, performance and target-device memory use still need integration testing.

### Opt-in live-chat Auto routing

`chat_routing.py` owns owner settings, keyword category selection, allowed-model
ordering and a single safe handoff. It records why the initial model was selected,
keeps short follow-ups with the previous Auto model only when the inferred topic
matches, and resets that preference for explicit topic changes. It never discovers models or chooses model
names from model output. `Assistant.ask` keeps the existing explicit-model path;
only `Auto` loads the private `grove-data/chat-routing.json` configuration. The
default is off, cluster models require separate consent, and fallback aliases
pointing to the same backend are not retried. The model can request a capability
handoff via a standalone marker; closed Markdown code examples are ignored and generic safety refusals are not rerouted. An explicit marker explanation, when available, is bounded and shown as untrusted model output.
Ollama streams internally to detect the marker early. The GGUF worker also
streams internally and returns a framed handoff with bounded partial text; it
still enforces the existing resident-process/RPC limits. Cluster jobs are not
streamed: a completed result can signal a handoff, but uncertain durable jobs
are never replayed. The dashboard polls an in-process session-scoped progress
snapshot while the request is in flight and persists final model-route metadata
alongside the turn in SQLite. History remains session-scoped, bounded and
independent of the model; failed attempts are not saved as chat turns.

## Ollama endpoint exposure and version floor

Grove's `ollama:` chat and `grove_doctor.py` read one endpoint from
`hailo_hat.ollama_endpoint()`: `GROVE_OLLAMA_HOST` (default `127.0.0.1`) and
`GROVE_OLLAMA_PORT` (default `11434`, or the Hailo LLM port when that is
selected). `ollama_exposure.py` reports that endpoint and two problems:

- **`exposed`**: the host is not loopback. Only literal loopback addresses and
  the name `localhost` count as loopback. Any other name is treated as exposed,
  because proving it is loopback would need a lookup.
- **`old`**: the server reports a version below 0.31.2. The doctor asks with one
  `GET /api/version`, reads at most 4 KiB, and treats an unreachable or
  unrecognised answer as "version not reported", never as an error.

Why this matters: Ollama's API has no authentication, and its `/api/create` and
`/api/blobs` routes accept uploaded GGUF data. Upstream issue
[ollama/ollama#16189](https://github.com/ollama/ollama/issues/16189) reports that
a crafted upload can crash the server or exhaust its memory. It was still open
when this section was written (2027-01-01). Upstream PR
[#17062](https://github.com/ollama/ollama/pull/17062), "harden GGUF create flows",
merged on 2026-07-06 and changes the GGUF readers and the create handler. The
first release that contains it is v0.31.2. v0.31.1 does not. The PR is a partial
fix, so 0.31.2 is a floor, not a clearance. The latest release checked on
2027-01-01 was v0.40.26.

Grove itself calls only `POST /api/pull` (`chat_model_setup.py`). It never calls
`/api/create` or `/api/blobs`. The exposure therefore comes from other clients
that can reach the same port.

What the doctor does not check:

- **The server's bind address.** Grove checks where it connects. An Ollama that
  the owner started outside Grove may still listen on all interfaces. Grove's own
  Ollama is started with `OLLAMA_HOST=127.0.0.1:11434` (`grove_ollama.py`).
- **Whether the version is current.** The floor is 0.31.2. Use the latest release.

To check the bind address by hand: on Linux, `ss -ltn | grep 11434` should show
`127.0.0.1:11434`, not `0.0.0.0:11434`, `*:11434` or `[::]:11434`. On Windows,
`netstat -ano | findstr 11434` shows the listening address. To fix it, set
`OLLAMA_HOST=127.0.0.1:11434` where Ollama is started, then restart Ollama.

The doctor never changes anything, and it adds only the version probe to its
usual host checks. `ollama_exposure.report(probe=False)` makes no network request.

## Prometheus metrics endpoint

`GET /metrics` on the dashboard returns Prometheus text exposition (format
0.0.4, `text/plain; version=0.0.4`). `metrics_export.py` writes it by hand with
the standard library. The route sits behind `authorized()` like every other GET,
so the Host allowlist applies and a scraper must use a host listed in
`GROVE_ALLOWED_HOSTS`. In shared preview the basic-auth check applies too. The
route is GET-only: a POST to it returns 403.

What is exported, and where each value comes from:

- `grove_build_info{version}`: the `VERSION` file.
- `grove_memory_total_bytes`, `grove_memory_available_bytes`: `memory_policy.host_memory()`.
  Available RAM is a snapshot, not a reservation.
- `grove_load_average_1m`: `os.getloadavg()`.
- `grove_temperature_celsius`: `/sys/class/thermal/thermal_zone0/temp`. Absent on
  hosts with no sensor, never 0.
- `grove_model_resident`: 1 when the dashboard process has a chat model loaded.
- `grove_process_resident_memory_bytes{process="dashboard"|"model_worker"}`: RSS
  from `/proc`. The worker sample is present only while a worker runs.
- `grove_asks_total`, `grove_ask_duration_seconds_total`: counters of completed
  chat requests and their wall time, counted in the dispatcher after the answer
  is produced. A failed request is not counted. Both reset when the dashboard
  restarts, which scrapers read as a counter reset.
- `grove_cluster_workers_configured`: workers listed in the cluster inventory. This
  is a configured count and does not check reachability. A missing inventory is
  0; an invalid one omits the sample.

Rules the module enforces: a reading that is unknown produces no sample, and a
family with no samples is omitted. Counter names end in `_total`. Label values
escape backslash, quote and newline. Values are finite numbers in base units
(bytes, seconds, celsius).

Not exported, because Grove does not record them at runtime. Tokens per second is
measured only by the `pi_ai` CLI benchmark. Model load time is not stored.
The dashboard's request timings are end-to-end latency, not tokens per second,
so they are not turned into a throughput metric.

Scraping does not take `state_lock`, so a scrape cannot wait behind a model answer.
Tests: `tests/test_metrics_export.py` (format rules, counters under threads, the
temperature reader) and `tests/test_metrics_route.py` (the route over a socket,
the ask counter through the real dispatcher, and the worker count). The reference
parser cross-check runs on demand with `GROVE_CROSSCHECK_PROMETHEUS=1` and
`prometheus_client` installed. It is not a Grove dependency.

## Build provenance for installers

`build-installers.yml` attests the files it tests and `publish-installers.yml`
verifies them before it uploads any release asset. The attestations are
GitHub artifact attestations made with `actions/attest@v4`.

- Windows leg: `GroveSetup-<version>.exe`.
- Raspberry Pi leg: `grove-<version>.tar.gz` and
  `zero-w/grove-zero-w-<version>.tar.gz`.

The attest steps come after every build and smoke step and before the upload.
Only files that passed are attested, and the attested files are the uploaded
ones.

Permissions are scoped. The workflow default stays `contents: read`. Only the
build job adds `id-token: write` and `attestations: write`. Publish adds
`attestations: read` and keeps `contents: write` and `actions: read`.

Verification: publish runs `gh attestation verify <file> --repo <repo>
--signer-workflow <repo>/.github/workflows/build-installers.yml` for each file.
A failure stops the run before the release is written. Release notes give the
same command to people who download a file.

```
gh attestation verify GroveSetup-<version>.exe --repo ahardkore/ai-model-
```

What this proves: a file was produced by a run of this repository's build
workflow, from the commit it names. It does not prove the source is safe. The
SHA-256 sidecars still show only that the file was not corrupted in transit.

Tests: `tests/test_build_attestation.py` checks the permissions, the order of
attest before upload and verify before publish, the attested paths, and the
`@v4` major. The YAML was parsed with PyYAML outside the suite, since the suite
is stdlib only. The signature check itself needs a GitHub run. Run a build with
`gh workflow run build-installers.yml --ref <branch>` and verify the result.

## Optional hands-free wake word

`wake_word.py` is the only module that imports openWakeWord. It is off unless
`settings.json` sets `wake_word.enabled` and `accept_licence`. The Pi Zero W
profile and the shared preview report it as unavailable, and never open a
microphone. Setup, licences and the privacy rules are in `docs/WAKE_WORD.md`.

Shape:

- `load_config()` validates the block. Relative paths resolve from the repo
  root. Missing or wrong-type values name the setting. Nothing is downloaded.
- `Listener` runs one daemon thread. It opens the microphone (`ArecordSource`:
  16 kHz mono S16_LE from `arecord`), scores each 1280-sample (80 ms) frame with
  `OpenWakeWordDetector`, and keeps at most one partial frame. A frame at or
  above the threshold, outside the cooldown, closes the microphone and then runs
  `on_trigger()`. The trigger is the five-second command capture and the chat
  answer. The listener then reopens the microphone.
- Two failure kinds. A configuration or unavailability error is fatal: the state
  is `error` or `unavailable`, and `start()` refuses until restart. A runtime
  microphone or model fault is `error` but not fatal, so `resume()` retries it.
- Pause and stop release the microphone under the lock. The thread checks
  ownership of its source before it treats a closed stream as a fault, so a
  pause, stop or trigger is never reported as an error.
- The heavy imports (`openwakeword`, `numpy`, `onnxruntime`, `scipy`) happen only
  when the detector opens. `wake_word` itself imports with the standard library.

Integration:

- `dashboard.py`: `wake_listener` is built in the `__main__` block and started
  when enabled. `/status` carries a `wake` object (state, reason, model name,
  threshold, trigger count, last heard text and answer). The `wakeWord` action
  with `{"on": true|false}` is the indicator's switch. The trigger takes
  `assistant_lock`, so it cannot overlap a chat answer or the microphone button.
  `listen_with_wake_paused()` pauses the listener only while it records.
- `assistant.py`: `wake_word_terminal()` implements `--wake` when the feature is
  on. The `--wake` phrase is ignored in that case.
- `requirements-wakeword.txt` holds the optional libraries. No Zero W
  requirements file changes.

Tests: `tests/test_wake_word.py` (stdlib, fake sources and detectors: config,
cooldown, microphone released before the command, pause and resume, error kinds,
the wiring, no file writes) and `tests/test_wake_word_runtime.py` (the real
openWakeWord path on synthetic fixtures, skipped unless the optional libraries
are installed).

## GGUF header estimate and bounded reads

`gguf_header.py` is a stdlib reader for the GGUF metadata that sizes a model's
runtime memory: the block count, the head counts, the key and value lengths,
and the vocabulary size. It stops reading once it has them, and it never reads
tensors. Versions 2 and 3 are accepted; version 1 is refused rather than
guessed at.

Every length the file declares is checked against the bytes left in the file,
and against a fixed cap (`MAX_KV_COUNT`, `MAX_KEY_BYTES`, `MAX_ARRAY_ELEMENTS`,
`MAX_LAYER_ARRAY`, `MAX_DIMENSION`), before anything is read or skipped. A
crafted header cannot make the reader allocate more than a small bounded
amount. Upstream Ollama issue
[#16189](https://github.com/ollama/ollama/issues/16189) describes the failure
this prevents.

`estimate()` returns the resident need for one load, in bytes:

- the weights, which are the exact file size;
- the KV cache, for the requested context and cache type (f16 at 2 bytes per
  element; q8_0 at 34/32; q4_0 at 18/32, the llama.cpp block sizes);
- a logits buffer of `min(n_ctx, 512) * n_vocab * 4` bytes;
- a fixed 128 MiB runtime allowance.

`low_power.gguf_memory_error(path, n_ctx, cache_type)` uses this on the
pi5-4gb tight tier. It refuses a model whose estimate is above three quarters
of `MemAvailable`. `assistant.load_engine` passes the same context length
(2048 for the Qwen and teacher models, 1024 otherwise) and the cache type that
`gguf_worker` will set (`GROVE_GGUF_CACHE_TYPE`, defaulting to q8_0 on the
tight tier). When the header cannot be read, the check falls back to the file
size, as it did before. That covers a non-GGUF file, an unsupported version,
an adapter with no dimensions, and a malformed header. The laptop tier never
refuses.

The estimate is not calibrated. Its terms are exact or documented; the
runtime allowance and the logits term are round figures. Calibrate them
against resident memory measured on a Pi 5 before relying on the refusal for
more than a guard against swapping the board. `releases/v0.99-lora/adapter99.gguf`
(an adapter with no block count) is the repository's real-file case. It
reads, and it is refused by the estimate, so the size fallback applies.
Tests: `tests/test_gguf_header.py`, which cross-checks against the official
`gguf` package when it is installed.

## ICM context memory and folder workspaces

`icm_core.py` implements the deterministic half of Interpretable Context
Methodology (arXiv:2603.16021): a confined markdown `Workspace` (realpath
containment, no shell, 64 KiB per file / 8 MiB total / 1000 files), layered
`context_bundle` loading under a hard character budget, generated `_index.md`,
relative-link and contract-Inputs validation, disk `status`, and `walk_test`.
It is standard library only.

`icm_memory.py` applies those primitives to conversation history: one isolated
folder per Grove workspace under `<data_root>/icm-memory/sessions/`, with a
small catalog (`AGENTS.md`, `CONTEXT.md`), stable rules (`_shared/rules.md`),
shelves (`people/`, `topics/`, `events/`, `sessions/`) and generated indexes.
`file_turn` is deterministic and idempotent by SQLite turn id: it extracts
bounded signals and writes a digest linking to leaves, best-effort after every
answer. `retrieve` walks the catalog and scores leaves under `icm.budget_chars`
(default 1200), returning the text plus `files_read`, `chars`, `est_tokens`
and `saved_pct` accounting. `Assistant._icm_context` appends only non-catalog
results to the model policy as labelled evidence (not instructions), and
`Assistant._icm_file_turn` checks `session_state.current` before filing so an
answer in flight cannot refile after `/clear`. `icm_memory.walk` exposes the
`list_dir` / `read_file` / `grep` / `answer` tool loop for tool-capable
callers; Grove's default path is `retrieve`.

`icm_memory.consolidate` is the lifecycle step: it collapses duplicate notes,
moves daily digests older than `icm.keep_days` into `_archive/sessions/` (which
retrieval, indexing and the walk test skip) and rebuilds the generated indexes.
`icm_memory.retrieve` routes by the memory's own `CONTEXT.md` rules before it
scores terms, and returns a `trace` of catalog and leaf layers so the injected
context is auditable.

`icm_forms.py` owns the five shapes a workspace can take (pipeline, record
library, knowledge bundle, context map, system map): their shelves, stamps,
standalone `_tools/index.py`, and the structural checks each form must pass.
`icm_quotes.py` ports icm-architect's quote checker - verbatim matching against
`sources/raw/`, timed and paged positions, ordered cuts, negation guard and
`_meta/keep-out.txt` enforcement - as a library call rather than a script.
`icm_viz.py` renders a self-contained `_map.html` (inline CSS and SVG, no CDN)
so the map opens offline.

`icm_write.py` is the write side: `memory_write`, `memory_edit`,
`memory_append`, `memory_verify` and `memory_done` behind a mechanical fact
gate (typed frontmatter, verbatim quotes in `sources/raw/`, resolvable
citations, keep-out phrases, stub-first promotion), plus `verify()` which
demotes `verified` notes to `stale` when their evidence moves. Model writes are
therefore allowed, but only what a script can check is stored as a fact.
`icm_memory.walk(..., writes=True)` adds those verbs to a tool walk.
`icm_ingest.py` copies rows out of `assistant.db`, `packs.db` and the document
index into whichever ICM shape the target uses (memory leaves, `records/`,
`sources/raw/` + `concepts/`, `input/`), with provenance frontmatter and
content-compare idempotency; forms with no shelf are refused.

`icm_workspace.py` scaffolds numbered stage workspaces with contracts,
`_shared/rules.md`, `_shared/done.md`, a fresh-context check stage and a
standalone `_tools/check.py`, and validates them with `walk_test` before
returning. `plan_restructure` is read-only: it inventories, classifies, finds
referrers and flags case-folded collisions, but never moves files.
`brief()` renders a stage's cold start (entry catalog, contract, rules, done
definition, this run's material) inside a character budget; `save_output()`
files one stage result; `system_map()` composes the restructure inventory into a
readable map. `Assistant._icm_run` sends exactly that brief to the selected
model with an empty `recent` list - no chat history - and saves the answer, so
`/icm run <stage>` is one bounded model call per stage.

`dashboard_icm.py` exposes the corresponding local actions; mutations are
blocked in shared preview, and `dashboard.py` calls `icm_memory.clear` on
`/clear`. See [ICM_MEMORY.md](ICM_MEMORY.md) and [ICM_AUDIT.md](ICM_AUDIT.md).

## Database policy and history search

`database.py` owns versioned migrations for the core session schema, sets WAL
mode during migration, and applies a two-second busy timeout to shared session
connections in history, workspace, library, reader and tool paths. Database-busy
errors ask callers to retry; dashboard POST requests return HTTP 503 for them.
WAL allows reads during imports but does not permit concurrent writers. Use a
local filesystem that supports SQLite locking, not a network share. Back up a
live database through SQLite's backup API, not by copying only the `.db` file:
committed data can also reside in its WAL.

History search uses FTS5 with insert/update/delete triggers and session-filtered
results. Migration indexes existing turns once; allow time and extra disk space
for a large first migration. FTS is token-based rather than the previous arbitrary
substring match. Builds without FTS5 use a bounded fallback over the latest 1000
eligible turns; older matches may not appear. FTS results are limited after ranking;
common terms can still touch a large inverted-index posting list. This is not a
constant-time or hard real-time search guarantee.

Project scans now report unreadable entries as incomplete. Container tests refuse
incomplete snapshots instead of silently omitting files. Normal hidden/generated
path exclusions remain intentional and documented in the coding UI.

## Reminders: device-local wall time

Reminders deliberately retain the existing **device-local, timezone-free** policy.
New and restored inputs with `Z` or UTC offsets are rejected rather than silently
losing the offset. Check the Grove host's timezone (for example, `timedatectl`) and
enter its local time, even when using a remote browser. Changing that timezone or
moving a backup to another timezone changes when a wall-time reminder fires.
A repeated DST hour is ambiguous; a skipped hour is first observed as due after
the clock passes it. This is not an exact-instant scheduler. Existing stored rows
are not rewritten; review old reminders after moving a database or changing time.

## Browser tests

The optional browser tier requires Node.js 22 and Chromium:

```sh
npm ci
npx playwright install --with-deps chromium
npm run test:browser
```

CI runs this separately from Python/native tests. Playwright loads the real
`dashboard.html` in Chromium with deterministic API fixtures: denied storage,
workspace switching/clearing, pending-job reload recovery, draft approval and
recovery, Unicode writing imports, text export, unload warnings, and failed/busy/
malformed requests. The fixtures do not replace backend integration tests and
never execute a drafted file. To use an already-installed compatible Chromium,
set `CHROMIUM_EXECUTABLE_PATH`; the browser executable is not stored in Git.
Browser tools, downloads, and reports are excluded from the repository.

## Review-first PDF training

`training_data.py` extracts bounded text, cleans common PDF artifacts, reports
source-page quality, removes normalized exact duplicates, and creates a page- or
paragraph-level holdout when enough material exists. It never generates facts or
QA labels. `training_data_worker.py` runs this under the existing analysis-job
supervisor; `/prepare-training` accepts explicit local uploads and is disabled in
preview. Results contain private plaintext and follow analysis-job retention,
not workspace clearing. The browser stores only the job reference for reload
recovery; applying a prepared dataset and starting training are separate actions.
See README's PDF workflow for limits, optional OCR installation, failure cases,
and why retrieval is preferable for factual document questions.

`tiny.train` accepts `eval_every` and `patience` (CLI `--eval-every`, `--patience`).
Validation loss and best exports are evaluated at that interval, at the
first step and at the final requested step. Resume checkpoint writes have a
separate `checkpoint_every` interval (default 500); completion and early stop
always save the actual last step, including when periodic writes are disabled.
Patience and best-loss tracking restart each invocation. A final export is the
last step, not implicitly the best model; choose the separately saved `-best`
version. Non-finite losses abort rather than being accepted as a best snapshot.
`tests/test_training_data.py` includes real PDF generation/extraction, worker/HTTP
boundaries, OCR opt-in behavior, split/dedup tests, CLI overwrite protection and
resumable early stopping. The legacy `test_tiny` numerical tests are now part of
the supported regression tier as well.

## Low-CPU policy

`memory_policy.effective_memory()` caps host RAM by readable cgroup v1/v2
limits and remaining usage headroom. It checks common mounts, membership
paths from `/proc/self/cgroup`, and their parents; unlimited, malformed and
missing limits are ignored. Missing usage still caps availability at the
limit. It does not resolve arbitrary mountinfo layouts or reserve memory.
Hardware reports retain `host_memory_mib` separately; `memory_mib` and
training-size suggestions use the effective budget. The dashboard handles a
zero-MiB budget without invalid graph/bar arithmetic. Swap is excluded.


`cpu_policy.available_cpus()` considers host count, process affinity and common
root-mounted cgroup v1/v2 CPU quotas. Detection is conservative, not a complete
cgroup hierarchy resolver. `inference_threads()` defaults to at most two threads,
leaving one CPU for other work where possible; `GROVE_INFERENCE_THREADS` permits
a bounded override. GGUF, Ollama and the native decoder (`grove.cpp` reads
`GROVE_INFERENCE_THREADS` into `omp_set_num_threads` on OpenMP builds) use it,
while NumPy respects the existing operator-overridable numerical thread
defaults. Each output element is still accumulated by one thread, so a thread
budget cannot change decoded bytes. Headless
voice now applies those defaults before importing the assistant as well.

`low_power.py` is the opt-in laptop/convertible profile (`GROVE_PROFILE=laptop`).
It is deliberately *not* restrictive like `pi_zero`: it only supplies env
defaults (`setdefault`, so operator values win) for one decoding thread, single
BLAS/OpenMP threads, idle model release after 300 seconds, no retained speech
model and no idle autonomy jobs. `configure_cpu_threads()` applies it before any
numerical import, `hardware.report()` echoes the resolved values in `/status`,
and `inference_threads()` uses one thread as the profile default. `grove_doctor.py`
resolves the same values without mutating its own environment, so a report
matches what the server would do. Neither path blocks a feature, and neither
changes weights, conversations or job records.

Managed Ollama defaults to one parallel request and one loaded model; existing
operator environment settings and external service configuration are untouched.
`devices.listen()` caches one Vosk Model but never caches recognizers/audio;
`GROVE_SPEECH_CACHE=0` trades repeated loading for lower retained RAM.

The UI has one non-overlapping status scheduler: 15 seconds idle, 2.5 seconds for
visible Studio training, none while hidden. Job polling independently uses a
2/15-second visible/hidden interval. Visibility and tool-opening refreshes remain
immediate. A slow response schedules the next periodic poll after completion.

`tiny.evaluate(max_tokens=...)` optionally samples deterministic, evenly spaced,
non-overlapping holdout windows, bounding target tokens and forward passes.
Full evaluation remains the Python/CLI default. Dashboard requests default to
4096 targets and expose a zero/full setting. A budget is saved in resume options
and lineage, and sampled logs are labeled. Context and response-only masks remain
honored. The budget changes the loss estimate and can change early stopping; it
is not advertised as preserving the full-holdout score or proving model accuracy.
`benchmark_low_cpu.py` measures only this synthetic validation work.

`cpu_policy.lower_background_priority()` maps `GROVE_BACKGROUND_NICE` onto the
POSIX `nice` increment and, where `os.nice` does not exist (Windows), onto the
`BELOW_NORMAL`/`IDLE` priority classes via `SetPriorityClass`. Before this,
background workers ran at normal priority on Windows. Priority is a hint: a job
can still occupy an otherwise idle core. The idle scheduler also spawns its
child with the Windows below-normal creation flag, and a saturated HTTP handler
budget now replies `503` with `Retry-After` rather than closing the socket.

`tests/test_low_cpu.py` exercises quota/thread overrides, managed runtime limits,
model cache behavior and validation forward-call bounds. Browser clock tests
check polling backoff, hidden tabs and active-training cadence. No Raspberry Pi
speed, temperature or power claims are inferred from these portable tests.


## SD-card I/O and model lifecycle

`tiny.train(checkpoint_every=...)` / `--checkpoint-every` decouple optimizer-state
writes from `eval_every`. The default is 500 steps; zero saves only at completion
or early stop. Best-validation exports still occur on improvement. Tests compare
final arrays exactly across write cadences and verify early-stop resume steps.

Studio caches directory inventories, recovery scan signatures and parsed lineage
for up to five seconds, invalidating on inode/size/mtime/ctime changes. Lineage
callers get deep copies so failed publication cannot mutate the cache through a
shared reference. Status logs retain their separate bounded tail cache.

`Assistant.release_engine()` disposes the resident local decoder without changing
files or history. The dashboard's `releaseModel` action runs under `assistant_lock`
and also clears the one-shot speech cache. It is disabled in preview. Long-running
or failed requests update the activity timestamp in a finally block before the
lock is released. `model_lifecycle.py` starts an optional, stoppable idle-reaper
thread only when `GROVE_MODEL_IDLE_SECONDS` is positive. It uses a nonblocking
acquisition of that same lock and therefore never evicts an in-flight request.

Ollama is not represented by `Assistant.engine`, and the release button/reaper
never shuts down a shared Ollama runtime. `GROVE_OLLAMA_KEEP_ALIVE` instead sets
an explicit, validated per-chat-request keep-alive only when configured. Lifecycle
knobs trade retained RAM for reload latency and do not promise a smaller Python
RSS immediately. See README for configuration and the data-loss/I/O trade-offs.


## Startup and document delivery

`DeferredModule` delegates optional numerical specialists to normal importlib
imports on first attribute access. It does not alter `sys.modules`, install
import hooks, suppress errors, or change routing order. Assistant/dashboard
imports no longer require NumPy; features using these specialists can still
incur their import and model-load costs on first request. Tests check fresh
process imports to avoid false results from the test runner's module cache.

Dashboard startup only registers managed chat models. The existing serialized
inference-request path starts Ollama when required, keeping runtime readiness
waits off the server's startup path. Known managed chat names are also started
on demand from the terminal and shared completion path when a runtime root is
configured. The optional `GROVE_OLLAMA_ROOT` overrides only managed runtime and
model storage; the explicit absolute directory must already exist and be writable.
An already-running Ollama service remains authoritative for its own model files.
Managed setup checks model headroom plus runtime headroom when it must install;
shared-service disk usage is not inferred. The registration marker remains in
Grove data and does not move when external storage changes.

`StaticPage` retains identity/gzip page and asset representations behind a lock, rebuilding
on file device/inode/size/mtime/ctime changes. Gzip uses level 1 to bound the
one-time compression work. Weak ETags permit revalidation across encodings;
responses vary on Accept-Encoding and use private/no-cache (revalidation), not
no-store. Authentication still precedes this path. Dynamic JSON endpoints keep
their no-store policy. This caches only the static page, never conversation data.


### Browser critical path

Initial history and status requests run independently. HTML contains safe local
tools/Default selections until status supplies the full inventory. Chat rendering
and composer unlock no longer wait for reminder retrieval. Reminder fetches have
a five-second AbortController deadline, supersede earlier reminder requests, and
check both request identity and workspace before updating the DOM. Status uses a
ten-second deadline and clears its in-flight guard on failure so polling can
recover. Browser aborts are not server-job cancellation.

Status samples remain bounded at 120; device chart DOM is rebuilt only while the
health panel is visible, with the latest snapshot rendered on opening. Training
parameter estimation from the corpus is skipped during status refreshes while
Studio is closed, without suppressing explicit editor-change estimates.


### Bounded requests and stale-response suppression

The shared frontend JSON transport bounds both fetch and body parsing. It
classifies network failures and selected HTTP transient statuses, but never
retries itself. Only allowlisted job-status checks retry (three times with
4/8/16-second backoff, minimum 15 seconds hidden); terminal errors are not
retried. Recovery identifiers survive exhaustion. Failed/malformed submissions
must not be replayed automatically because processing may have succeeded.

Workspace rendering checks monotonically increasing request/panel revisions,
the originating session and dialog liveness. Diagnostics use the panel revision;
late successes and failures are ignored. Opening another workspace clears old
record lists before fetching. Save completion clears editor fields only if they
still equal the submitted values. UI deadlines and revision changes do not
cancel database mutations or alter server-side session authorization.


### Structured Studio progress and lightweight status

`studio_train.py` wraps stdout with `training_progress.ProgressOutput`, forwarding
text unchanged while recognizing completed metric/early-stop lines once. The
wrapper atomically replaces a small JSON snapshot (versioned schema, last
message, up to 100 samples per series); it does not modify the trainer's maths,
random stream, checkpoint cadence or exports. Failed writes warn once and disable
snapshot publication for that invocation. New launches clear old snapshots.
`read_progress` bounds input at 32 KiB and rejects invalid/nonfinite metrics.
Studio caches parsed snapshots and falls back to existing bounded log parsing
when snapshots are absent/invalid or the log contains newer diagnostics.

`Studio.status(details=False)` omits log/progress reading, lineage parsing and
inventory scans. It still reports running/stop/resume/preview state and performs
cached completion recovery when idle. `/status?details=0` selects this shape;
`/status` and programmatic `status()` remain backwards-compatible full status.
The browser selects full status only while Studio is open and follows an
in-flight lightweight request with a full request when needed. Recovery scans
are skipped while training owns the lock; completed outputs recover when idle.


### API boundary schema and worker response validation

`request_validation.py` owns the supported action set, basic required-field/type
schema and session identity validation. `do_POST` validates decoded JSON before
lock selection and dispatch, returning structured `invalid_request` errors with
a field name. Upload session headers use the same session rules. Sessions are
not silently trimmed/renamed. Unknown additive fields remain compatible;
recognized fields get strict types. Registered model/profile checks apply to
inference requests. Domain constraints, path containment, preview checks and
authorization remain in their original owners. Internal direct `dispatch` calls
are not substitutes for the validated/authenticated HTTP boundary.

`Worker.generate` clears scores before I/O and rejects use after closure. Malformed
response prefixes or statistics (missing separator, nonnumeric/nonfinite or
out-of-range scores) close the worker, matching transport-error disposal. The
native -1 no-samples sentinel maps to None. Complete '-' rejection frames remain
application errors and do not desynchronize a framed stream, so they do not
force a reload. Protocol tests exercise both normal and malformed frames.


### Opt-in writing recovery

Browser draft copies are separate from SQLite sessions and downloaded writing
projects. The recovery module binds the editor to a workspace name, requires
explicit consent before localStorage writes, debounces changes for one second,
and attempts a save on editor close/pagehide. It stores the existing writing
project shape inside a versioned record. Loaded copies require explicit restore
or deletion before autosave can replace them; restore validates field limits and
never assigns text as HTML. Storage errors warn without discarding editor text.
A confirmed deletion removes that workspace's record and disables recovery.

An active generation/import blocks rebinding the editor to another workspace,
preventing its late result from being stored under a newly selected name.
Session names are not authentication, localStorage is plaintext, and browser
quota/cleanup/multiple writers can still cause loss. There is no server copy,
encryption, cross-device synchronization or multi-tab transaction guarantee.


### On-demand authoring scripts

The canonical asset map distinguishes eager `SCRIPTS` from `OPTIONAL_SCRIPTS`.
Only eager scripts appear as deferred document tags. The editor loader fetches
optional scripts using same-origin allowlisted script URLs, sequencing recovery
support before Writing. Cached promises prevent concurrent/repeated execution.
Network errors remove failed entries for retry; a UI timeout retains the
underlying load so late arrivals do not cause duplicate global declarations.
The launcher opens the feature only after all dependencies finish, and reports
failures outside the dialogs so chat remains available.


## Explicit public-source internet access

`internet.py` is imported only for `/online` and `/online-read`. Web access
is on by default: only an explicit `internet.enabled=false` (or
`"internet": false`) disables it, via the one shared predicate
`internet.is_enabled` that every web gate uses. The built-in preview
configuration omits the key, which under that rule means on. The fixed API host/path construction supports
Wikipedia search/introduction extracts and GitHub public-repository search,
not general URL retrieval. HTTPSConnection uses normal TLS verification and
no environment proxy or browser credentials. Response sizes are bounded,
redirects and compression are rejected, and a watchdog closes the active socket
on timeout (OS DNS lookup timing is outside that cancellation mechanism).

Only the explicit query/title is encoded into API parameters; neither prior
turns nor model prompts are sent. Source results are not passed to an agent,
executed, downloaded as programs or treated as operational instructions. The
assistant records the visible result in the originating session, preserving
normal local history behavior. Provider errors/rate limits become user-facing
lookup errors, with no automatic replay. Public lookup works independently of
optional numerical/model backends and bypasses managed-model startup.

The browser integration tier runs against the actual server with real auth,
isolated temporary state and no route mocks. Deterministic frontend tests still
cover slow/failing providers/assets; internet provider unit tests mock responses
and validate encoding, opt-in, limits, malformed data and fixed egress. A live
GitHub smoke test was performed; Wikipedia egress is unavailable in this sandbox.

## Startup follow-up (without device profiling)

Additional specialist modules in `assistant.py` now use the existing explicit
DeferredModule mechanism. Dashboard pack operations also resolve lazily;
diagnostics imports happen on first diagnostics/RSS use, not module import.
No global import hook or background model warm-up is introduced.

`hardware.identity()` caches only board name, platform architecture and host CPU
count for the process lifetime. Available CPUs, inference-thread policy, cgroup
memory, free memory, temperature and load remain live. Model discovery and job
state are deliberately not TTL-cached: external installs/training must remain
visible without introducing uncertain invalidation rules.

`memory.history_page()` reads a bounded keyset page through the existing
(session,id) index. Cursor validation rejects booleans, nonintegers and values
outside positive signed 64-bit IDs before dispatch. Every query includes session
identity. The assistant's existing recent-context history API is unchanged;
the dashboard uses page metadata for its explicit earlier-messages control.

Frontend version snapshots are static public application bytes only, never
workspace/session data. Authentication runs before both versioned and legacy
asset routes. Private cache headers are not permission to share assets via a
public proxy. Restart after frontend edits; old version URLs may be unavailable
after restart and clients should reload the shell in that case.

## Explicit reasoning reliability helpers

`reasoning_tools.py` is loaded on first relevant request. `/coach` is intercepted
before model routing, records its result in normal session history, and requires
explicit JSON approval for new preference/plan/correction records. Deterministic
natural-language calculator/conversion routes do not execute model-generated
requests. The HTTP dispatcher bypasses managed-runtime startup for these pure
routes; optional model review retains normal model startup behavior. `/coach evidence`
uses `evidence_retrieval.py` for transparent synonym/plural expansion and bounded
strict-plus-fallback FTS5 candidates. It prioritizes term coverage, phrase and
filename, discloses partial matches and cites possible numeric disagreements.
It never promotes retrieval to verified truth or indexes other workspaces.

Persistence uses existing `notes(session,title,body)` under `grove-coach/` rather
than separate unmanaged files. SQLite transactions preserve atomic updates and
session predicates on every record operation. Existing backup/restore/clear
therefore includes these records. Restored JSON is untrusted: size/type checks
and plan dependency validation apply before transitions. No generated plan
executes tools, and no correction automatically trains or changes saved facts.

Optional verification invokes a configured chat backend once through the shared
completion path, with a bounded prompt and the existing completion token limit.
It is a critique, not an independent verifier. The deterministic evaluation
runner uses temporary indexed documents and synthetic cases only; no private
workspace records are included in CI or evaluation output by default.
