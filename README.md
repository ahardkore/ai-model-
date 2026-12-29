# Pi AI starter

Three independent offline CLI modes, not a newly trained multimodal network. Use 64-bit Raspberry Pi OS. Each invocation loads just one component and reports elapsed time on stderr. For sustained use, keep models resident rather than repeatedly launching the CLI.

## Which installer should I use?

| Your situation | Use |
| --- | --- |
| 64-bit Pi (Pi 4/5, Pi 5 + AI HAT) from a checkout of this repo | `sh install.sh` |
| 64-bit Pi from a release download (no checkout) | the `grove-v<version>` release archive, then `sh install-pi.sh` |
| Windows | `GroveSetup-<version>.exe` from the `grove-v<version>` release |
| Original Raspberry Pi Zero W (32-bit) | the `grove-zero-w-v<version>` release archive, then `sh install-zero-w.sh` (in a checkout it instead builds the decoder from `grove.cpp`) |

Release installers bundle all models Grove ships and download nothing at install time; `install.sh` from a checkout is the developer/maintenance path (services, Hailo variants). The current version is the repo-root `VERSION` file.

## Raspberry Pi Zero W (512 MB, single-core ARMv6)

The original Zero W is 32-bit only and cannot run the 64-bit stack above. It has its own edition: a stdlib-only install, an ARMv6 build of the native decoder, small `.grove` models, and a profile that switches off training, NumPy models, GGUF/Ollama chat, browser research, OCR and background jobs while answering with a reason when something asks for them.

```sh
sh install-zero-w.sh --dry-run   # see the plan
sh install-zero-w.sh             # build + user service, loopback only
sh install-zero-w.sh --lan       # also serve it on your network (no password)
```

See [docs/PI_ZERO_W.md](docs/PI_ZERO_W.md) for what runs, what does not, and why. Pi Zero 2 W, Pi 4 and Pi 5 keep using `install.sh`.

For the Pi 5 with a Raspberry Pi AI HAT (Hailo) — what runs on the board alone, what the hat adds, and how to set up both — see [docs/PI5_AI_HAT.md](docs/PI5_AI_HAT.md).

Autonomy and web access are on by default, and every user-changeable JSON setting (`settings.json`, `improvement.json`, `commands.json`, plus the idle-goals and Auto-routing files) is manageable from **Conversation settings** without editing files by hand — see [docs/USER_SETTINGS.md](docs/USER_SETTINGS.md).

The Windows installer now ships a native decoder (`grove.exe`, built from the same `grove.cpp` with the same `-O3` optimisation as the Linux build: about three times the tokens per second of the earlier `-O2` Windows binary, with byte-identical output) and every bundled `.grove` model, so Windows gets offline native chat without Ollama. Model files are mapped read-only and output is byte-exact; the Windows build is compiled by CI and exercised there by installing the built installer and decoding a bundled model. Large chat models still come from Ollama: install it from `ollama.com/download`, leave it running, and **Install a chat model** only downloads the model and registers it.

The Zero W has its own download, `grove-zero-w-v<version>`: a 23.9 MB archive that already carries all 17 models the board can load (4.6 MB), so it installs with nothing copied in and nothing downloaded. The 64-bit Pi and Windows installers stay in `grove-v<version>`. Release archives normally leave `models/` out; `build_release.py --with-models --model-count 0` builds the self-contained Zero W one.

## Quick navigation and development

- **Contributors:** [architecture, ownership and test tiers](docs/ARCHITECTURE.md).
- **Frontend:** [dashboard file layout and development](web/README.md).
- **Autonomous development:** [evidence-based planning and repair](docs/DAILY_IMPROVEMENT.md#host-aware-autonomous-planning), [20 bounded autonomy improvements](docs/BOUNDED_AUTONOMY.md), and [feedback tactics, owner handoff, self-built tools and REA](docs/AUTONOMY.md#feedback-tactics-owner-handoff-and-self-built-tools).
- **Reasoning skills:** [200 fixed advisory skills in two sets for general questions, research and writing](docs/REASONING_SKILLS.md).
- **Chat model safety and coding skills:** [managed model alignment, Grove controls and GitHub references](docs/CODING_SKILLS.md).
- **Raspberry Pi Zero W:** [the 32-bit, inference-only edition](docs/PI_ZERO_W.md).

- **Dashboard and assistant:** [setup and privacy](#grove-assistant-and-dashboard).
- **CLI:** command classification, chat and image examples below. Model weights and optional backends are separate.
- **Development tests:** Python 3.11 and a C++17 compiler are needed for this focused regression suite:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
python run_tests.py
```

The optional Chromium UI regression tier is described in the [contributor guide](docs/ARCHITECTURE.md#browser-tests); it runs in a separate CI job. Reminder times are explicitly [device-local wall time](docs/ARCHITECTURE.md#reminders-device-local-wall-time), not portable UTC instants.

This suite uses temporary data and builds a test native binary. The full `python -m unittest` discovery includes additional experiments that may require extra dependencies, data, models or hardware; it is not the minimal smoke test. `install.sh` remains the Pi deployment installer.

## Internet lookup (on by default)

Web access is enabled by default, while ordinary questions stay offline: only
explicit public-source requests go online. To turn web access off, set
`internet.enabled` to `false` in `settings.json` — or untick it under
**Conversation settings → JSON config files**, which applies immediately:

```json
"internet": {"enabled": true}
```

Then use the **Library → Internet lookup** panel (each search asks for
confirmation), or type an explicit command in chat/the terminal:

```text
/online wiki Raspberry Pi
/online-read Raspberry Pi
/online github raspberry pi audio
```

Wikipedia search returns up to five titles/snippets/source links; `online-read`
requests a short plain-text article introduction, not the full page. GitHub
search returns up to five public repository descriptions and links. Results
are displayed as external reference material, not synthesized or verified
answers. Check the sources, timeliness, licenses and repository safety yourself.
Explicit internet commands do not start a model runtime just to perform lookup.

Only the entered query/title is sent, using fixed HTTPS API origins
`en.wikipedia.org` and `api.github.com`; conversation history is not uploaded.
Providers can log requests and impose rate limits. Requests send no API keys,
cookies or credentials, ignore proxy environment settings, reject redirects,
and cap responses at 512 KiB. Socket timeouts plus a 20-second request watchdog
bound normal network waits; OS DNS resolution may have its own longer timeout.
There is no arbitrary URL fetching, login, JavaScript execution, automatic
link-following, or execution of source instructions. Ordinary chat never decides
to go online automatically. Explicit lookup commands/results are saved in local
conversation history like other turns.

Lookup is off by default and unavailable in the shared preview. This setting
controls these lookup tools, not separately approved model/pack downloads.
The development sandbox has a restricted outbound-host list: a live GitHub
repository-search smoke test passed; Wikipedia is covered by mocked tests but
could not be live-tested here. Internet availability on your Pi depends on its
network and provider policies. No new runtime dependencies are required.

## Add material in the dashboard

The dashboard has five section shortcuts: **Chat** (conversation), **Library**
(documents and reference collections), **Training** (data preparation, model
runs and evaluation), **Workspace** (tasks, notes and history), and **System**
(device health and diagnostics). System labels its readings as device-wide and
loads workspace records only when you select a workspace section. Writing and
coding remain in **Create & organize**. These shortcuts open existing panels without switching your memory
workspace or discarding unsaved work. Library/reference tools and calculation
utilities are grouped separately; advanced controls remain collapsed.


1. Choose **Library** in the section navigation and select your files, then choose **Add material**. The dashboard supports text, Markdown, selectable-text PDF, EPUB, DOCX and CSV. Wait until the import finishes; scanned PDFs without selectable text need OCR separately.
2. Enter a question and choose **Find passages**. Grove searches the current workspace and shows relevant passages in the conversation. Check the source: matching text may not answer the question. Adding material does not change a model's weights. Imported books are not included in workspace backups and are removed when you clear the workspace.
3. To train weights instead, choose **Train a small model**, paste text or choose a text file, pick a starting point and start training. This produces a separate experimental Studio model, not a retrained installed `.grove` model; its answers may be unreliable and training can reproduce the input. A new run replaces the working resume checkpoint (not saved versions). Once finished, select a saved version and **Use this model**. Advanced settings and tests are available in the training panel.

In a shared preview use only public sample material. A workspace name is not a password.

## Running on Raspberry Pi and low-CPU systems

### Laptop, convertible or other modest PC

If Grove makes the whole machine sluggish and the fan run, measure before
changing anything:

```sh
python grove_doctor.py
```

It reports CPUs, RAM, load, the settings actually in effect, local model and
`grove-data/` sizes, whether a second Grove process or Ollama runtime is
running, and then prints one copy-and-paste line per problem. It reads and
measures only.

For that class of machine there is a **low-power profile** that changes resource
defaults and blocks nothing: one decoding thread, one BLAS/OMP thread, the
resident model released after five idle minutes, and no retained speech model.
Idle autonomy stays on by default under this profile. Enable it with the **Grove (low power)** shortcut on
Windows, or `GROVE_PROFILE=laptop` before launching elsewhere. `GROVE_IDLE_AUTONOMY=0`
on its own stops background development jobs on any machine. Background workers
now also drop to `BELOW_NORMAL` priority on Windows, where the Linux `nice`
adjustment previously did nothing. See [docs/LOW_POWER.md](docs/LOW_POWER.md) for
every value, how to override it and what to try next; these are responsiveness
defaults, not speed guarantees and not a different decoding result.

On Windows the installer also adds a **Grove app** shortcut that opens the
dashboard in its own app window (Edge/Chrome `--app` mode with a clean
Grove-only profile — no tabs, address bar, or extensions) instead of the
default browser. `GROVE_APP=1` in `grove-local.cmd` makes every launcher
behave that way; with neither Edge nor Chrome installed it falls back to the
default browser. The shell changes, not the load profile — pair it with the
low-power shortcut above when the machine itself is the bottleneck.

When every request slot is busy, the dashboard now answers `503` with
`Retry-After` instead of dropping the connection, so a saturated machine shows a
retryable error rather than a failed page load. RAM reporting also works on
Windows now (Win32 API instead of a missing `/proc`), so the device panel and
the training-size suggestion are no longer empty there.

### Faster startup and page loads

Coding and Writing scripts now load only when those tools are first opened.
The launcher shows loading/error feedback; subsequent opens reuse initialized
scripts. A failed connection can be retried without affecting chat, and a slow
asset response cannot cause duplicate script execution after a UI timeout.
First opening an optional editor may take an extra network round trip; its
markup remains in the page and runtime/model loading costs are unchanged.


Dashboard API requests now receive shared boundary validation before dispatch:
JSON must be an object with a supported action and a nonempty session name
(up to 200 characters, without control characters). Required fields and known
field types are checked, including integer/boolean distinctions and finite
learning rates. Model/profile choices are checked against configuration for
inference actions. Validation failures return HTTP 400 with `error`,
`code: "invalid_request"`, and `field`; callers should not retry unchanged input.
Existing endpoint-specific path, range, permission and preview checks remain.
Previously tolerated malformed input, such as numeric strings for integer
settings, is now rejected rather than implicitly coerced.

Native worker replies now validate statistics-frame separators and finite
probabilities in range, accepting the runtime's -1 "no samples" sentinel.
Malformed replies dispose the worker and clear any previous score; the next
inference can reload it. Complete application-error frames remain reusable.
Token prediction scores still do not establish factual accuracy.


While Training is closed, the dashboard requests `/status?details=0`, which
omits lineage, saved-run inventory and loss curves. Opening Training fetches the
full status immediately, including when a lightweight poll was already in
flight. The legacy `/status` response remains full for existing clients.
Completed-run recovery still occurs when idle so newly finished models register.

Studio training now publishes a bounded `training-progress.json` alongside its
log, atomically replaced at the existing metric-reporting cadence. The wrapper
forwards stdout unchanged and retains at most 100 training/validation samples;
status no longer needs to reparse up to 1 MiB of a growing log for those samples.
Missing/invalid snapshots and newer log diagnostics fall back to log parsing.
Progress-write failures warn and disable further snapshot writes for that job,
without stopping training. Existing checkpoints, evaluation and model weights
are unchanged. This adds one small file replacement per reported metric line;
it is not power-loss durability and does not publish a write for every step.


Conversation history now loads independently of device/Studio status, so a slow
status scan does not block the chat feed. Built-in tools and the Default profile
are available while the installed-model list loads. Completed answers render
before background reminders finish; reminder fetches time out after five
seconds and stale results from a previous workspace are discarded. Status
fetches time out after ten seconds, allowing the normal polling loop to retry
rather than remaining stuck indefinitely. These browser timeouts do not cancel
server-side database work.

Other JSON requests now use shared deadlines covering both headers and body
parsing: ordinary reads and diagnostics use 15 seconds; inference/mutations
normally use 180 seconds; document uploads use 150 seconds; pack installation
uses 300 seconds. Errors restore existing UI controls. A timeout does **not**
prove a write failed, so check the result before manually retrying. Mutations
are never automatically replayed.

Job-status checks retry transient network failures and HTTP 408/429/500/502/503/504
up to three times after the initial failed check, with 4/8/16-second backoff
(at least 15 seconds while hidden). A successful check resets that failure
budget. Exhaustion leaves the saved job ID available for reconnection; an
unknown-job response clears it. This retries checks, not job submission.

Workspace requests discard responses that belong to an older search, panel or
memory session. Diagnostics cannot overwrite a panel selected while a check
was pending. Saving a note or task also preserves new text typed while the save
was in progress. These guards affect presentation, not whether server-side
mutations finish. Reopen/refresh the workspace to confirm changes after an
interrupted or superseded request.

Device charts are built only when Device details is open (the bounded sample
history is still retained). Closed Studio panels no longer rescan the training
corpus to refresh parameter estimates on every status poll. Opening the panels
renders their current data.


Optional numerical planner, ranking, library-QA and transfer specialists now
import on first use instead of delaying the console/dashboard startup. Their
first use can still pay that import cost; model loading and inference speed are
unchanged. The dashboard registers installed chat models immediately but starts
a Grove-managed Ollama runtime only when a relevant inference request needs it,
not before the HTTP server opens. Setup/download jobs retain their existing
behavior. A first chat after restart may therefore take longer than later ones.

The dashboard document is cached in server memory, compressed once per file
version for gzip-capable browsers, and revalidated with an ETag on reload.
The HTML is private-cacheable but must be revalidated; APIs, history and status
retain their existing no-store policy. Authorization is checked before page or
304 responses. File changes invalidate the cached HTML without restarting.

Initial optimization measurements (seven fresh Python processes per version,
BLAS threads fixed to one) reduced median assistant import/compile time from
0.145 s to 0.065 s. HTML transfer size fell from 106,327 to 37,459 bytes with
gzip. These are sandbox measurements, not Raspberry Pi startup timings or
end-to-end page-load guarantees.


Use **64-bit Raspberry Pi OS** and `./install.sh` for the native C++ runtime.
Start with **Built-in tools**, cited document search, or a small `.grove` model.
The installer’s compact chat model is optional; loading a larger model does not
make a low-memory device suitable for it. Keep model processes resident for
repeated requests instead of launching a fresh CLI for every question.

Grove now uses conservative resource defaults:

- Hardware reports and training-size suggestions use the smaller of host RAM
  and readable Linux cgroup v1/v2 memory limits, with available RAM capped by
  cgroup usage. The dashboard RAM meter shows this effective budget;
  `host_memory_mib` in the report preserves host totals. Common cgroup mounts
  and nested memberships/parents are checked. Nonstandard mount layouts may
  fall back to host RAM. This is a changing estimate, not a reservation or OOM
  guarantee; swap is not counted as model capacity. Suggestions do not change
  your selected training settings or enforce admission limits.

- BLAS/OpenMP numerical thread defaults remain one, unless explicitly set by
  the operator before launch. The dashboard, background workers and headless
  voice service apply these before importing numerical backends.
- GGUF and Ollama chat use a small inference-thread budget (normally one or two),
  accounting for CPU affinity and common Linux cgroup quotas. Larger machines
  can opt in to more threads; fewer threads favor responsiveness and are not
  guaranteed to maximize tokens per second. Effective CPU/thread counts are
  included in `/status`; the dashboard shows available rather than just host cores.
- Grove-managed Ollama defaults to **one loaded model** and **one parallel
  request**, avoiding multiple model/KV allocations. Explicit `OLLAMA_NUM_PARALLEL`
  and `OLLAMA_MAX_LOADED_MODELS` values are respected. These defaults do not
  reconfigure an already-running external Ollama service.
- Idle dashboard status checks run every **15 seconds**, versus **2.5 seconds**
  while the training dialog shows a running job. Hidden tabs do not poll status;
  becoming visible or opening Advanced tools refreshes immediately. Active job
  polling is separate: two seconds visible, fifteen seconds hidden.
- Repeated dashboard microphone requests reuse **one Vosk model**, but create a
  new recognizer each time. This avoids repeated disk/model initialization while
  retaining model RAM. Set `GROVE_SPEECH_CACHE=0` on memory-constrained devices to
  release it between requests instead. Restart Grove after replacing speech-model
  files; backend callers can also call `devices.release_speech_model()` while idle.
  The headless voice loop already keeps its model resident.
- Background jobs retain their lower OS scheduling priority (`nice +10` by
  default), so interactive work has preference. This is **not** a thermal or CPU
  quota: sustained jobs can still occupy an otherwise idle core.

For example, launch with one inference thread:

```sh
GROVE_INFERENCE_THREADS=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
  .venv/bin/python dashboard.py
```

`GROVE_INFERENCE_THREADS` accepts 1–64 and is clamped to the detected available
CPU count. Invalid values fall back to conservative defaults. Container CPU
reporting is approximate; unusual/nested cgroup layouts may need an explicit
thread setting. With a user service, add `Environment=GROVE_INFERENCE_THREADS=1`
under `[Service]` using `systemctl --user edit grove.service`, then restart it.

### Reduce SD-card writes and release idle model RAM

Validation and resume-checkpoint intervals are now independent. The dashboard
checks validation every 100 steps by default but writes full optimizer/resume
state only every **500 steps** (plus completion or early stop). This avoids a full
checkpoint write at every validation check. **Best-validation model exports are
still saved on improvement** and can still cause writes; they are not optimizer
checkpoints. Changing checkpoint cadence does not change sampled training windows,
optimizer arithmetic or final weights.

Use **Resume checkpoint every N steps** in training settings, or CLI
`--checkpoint-every 500`. Zero saves a resume checkpoint only on successful
completion or early stop. A manual stop, crash or power loss may lose progress
since the last periodic checkpoint; a newly started run may have no resume state
yet. Completed and early-stopped runs save their actual final step. Atomic file
replacement is used, but is not a guarantee against filesystem/power failure.

For memory reclamation, **Conversation settings → Release local model memory**
releases resident `.grove`, GGUF and NumPy inference models plus the cached
one-shot speech model. It does **not** delete models, conversations, libraries or
training jobs. Busy inference returns a retryable error rather than unloading a
model in use. The next request reloads the model, so expect additional latency.
Releasing objects does not guarantee an immediate drop in reported Python RSS.

Optional automatic release is disabled by default to preserve warm-model speed:

```sh
GROVE_MODEL_IDLE_SECONDS=120 .venv/bin/python dashboard.py
```

This only releases a local inference model after inactivity and after acquiring
the same lock used by interactive requests. Active assistant/model requests defer
the timeout; history/status polling does not. The check runs at most every 30
seconds, so release can happen somewhat after the configured timeout. Speech
cache is not automatically released by this timer—use the manual button or
`GROVE_SPEECH_CACHE=0` for that. Idle release accepts 0–86400 seconds; invalid values
disable it. It is not a model eviction policy for the separate headless service.

Ollama models have a separate lifecycle. To request a shorter keep-alive after
Grove's Ollama chat requests:

```sh
GROVE_OLLAMA_KEEP_ALIVE=60 GROVE_OLLAMA_TIMEOUT=900 .venv/bin/python dashboard.py
```

The value is integer seconds (0–86400). Zero asks Ollama to unload after the
request, which saves retained memory but can make every request pay model-load
cost. If unset, Grove leaves Ollama's keep-alive default unchanged. These requests
also apply when using an external Ollama server on the configured local port;
other clients may keep its model active. The manual local-release button does
not send an Ollama unload request. Review this trade-off before using zero.

Unchanged Studio model inventories and lineage files are cached. High-resolution
file/directory signatures invalidate the caches after changes; a five-second
fallback refresh handles coarse filesystem timestamps. Returned records are
copies, so editing a response cannot mutate the cached/persisted lineage.

### Keep PDF training validation affordable

Dashboard training now defaults to scoring **up to 4,096 target tokens** from
fixed, evenly spaced holdout windows at each validation check. This can avoid
re-reading an entire long PDF holdout every 100 steps. It does not remove text
from the prepared dataset, reduce the training context, or change training
examples. Sampled loss and early stopping can differ from a full evaluation;
compare runs only with the same holdout, budget and context. Dialogue validation
still counts response tokens only; windows without response targets are skipped.

Set **Validation target-token budget → 0** for full validation. The standalone
trainer also supports `--validation-tokens 4096` and defaults to full validation
unless that flag is supplied. Settings are saved for resume and recorded in model
lineage; logs label sampled validation explicitly. A final independent accuracy
check remains necessary—sampled prediction loss is not a factual benchmark.

To measure this specific cost on your device, without downloading a model:

```sh
.venv/bin/python benchmark_low_cpu.py --tokens 32768 --budget 4096 --repeats 3
```

This is a synthetic validation microbenchmark, not a Pi performance guarantee or
an accuracy measurement. Test your real model and corpus, watch temperature and
available RAM, use adequate power/cooling, and avoid concurrent OCR/training on
small Pis. Native ARM64 and browser regressions are configured in CI; physical
Pi hardware and peripherals still need device-specific validation.

## Easier PDF training (local dashboard)

For factual questions about a PDF, **Teach Grove → Add material → Find passages**
is usually the better first step: it retrieves cited source text instead of
expecting a tiny model to memorize the document. Check the cited pages yourself.
Raw-document training does **not** establish question-answering accuracy and does
not retrain an installed Ollama/GGUF model.

To train a separate small model, open **Advanced tools → Train a small model**:

1. Choose a PDF (or TXT, Markdown, CSV, EPUB or DOCX) under **Start with a PDF or
   document**, then choose **Prepare and review text**. The ordinary training-file
   picker also recognizes PDFs and routes them through preparation, never as
   raw PDF bytes. Preparation is local and does not train or change a library.
2. Check the page/source sample, empty/sparse-page warnings, duplicate counts and
   reading order. Repeated page-edge headers/footers and page numbers are removed
   by default; you can keep them. Common typographic ligatures and soft hyphens
   are normalized. Joining line-end hyphenated words is **off** by default because
   it can alter legitimate words. Try layout extraction for difficult PDFs, but
   neither extraction mode guarantees correct columns, tables, formulas or captions.
3. Download the **full prepared dataset** to inspect all retained text. Where
   possible, roughly 20% is held out by whole page; very short documents use
   paragraphs instead. Exact duplicate pages and whitespace/case-normalized
   duplicate paragraphs are removed, including across the split. Similar or
   paraphrased content can still leak: this is a same-document prediction holdout,
   **not an independent accuracy test**. Very small results have no automatic
   validation; provide your own separate file rather than trusting training loss.
4. Choose **Use reviewed text and suggested settings**. This fills editable
   training and validation text, starts from scratch with UTF-8 byte encoding,
   and selects a small Nano (or optional Micro) configuration. The initial budget
   is 1,000 steps with validation every 100 on up to 4,096 sampled target tokens; when a holdout exists, early stopping
   uses three checks without improvement. These are starting settings, not a
   speed or quality guarantee. A large PDF needs more coverage than a short run.
   A selected validation file overrides the editable validation text.
5. Explicitly choose **Start training**. A new run replaces the working resume
   checkpoint after startup succeeds; saved versions remain. Prefer the saved
   **-best** validation snapshot over merely choosing the last step. Validation
   loss measures text prediction, not truth. Test representative questions against
   the original PDF before relying on any answer. Nothing changes the active model
   until you choose **Use this model**.

Preparation supports cancellation and same-tab reconnection after reload. It
shares the analysis-job slot with comparison, indexing and library-search
training. Limits: 256 MiB upload, 2,000 PDF pages, 1 MiB extracted UTF-8 text,
1 GiB worker address space, 300 CPU seconds and a 600-second wall-clock watchdog.
Split larger or particularly complex documents. The whole operation fails rather
than silently truncating text when these size limits are exceeded. Preparation is
disabled in shared preview. Private plaintext results remain in retained analysis
job records until normal pruning or explicit offline deletion; workspace backups
and clearing do not remove downloaded datasets or those job records. Unsubmitted
editor changes are not recovered after reload; download your dataset first.

### Scanned PDFs and OCR

OCR is explicit and optional. Preparation's **OCR pages without text** uses the
existing local English OCR backend. It does not install or download anything.
Install Tesseract with English language data and the virtual-environment packages
`tesserocr`, `pillow`, and `pypdfium2`; platform builds may also need Tesseract and
Leptonica development libraries. For example, on Debian/Pi OS:

```sh
sudo apt install tesseract-ocr tesseract-ocr-eng libtesseract-dev libleptonica-dev
.venv/bin/python -m pip install tesserocr pillow pypdfium2
```

Set `TESSDATA_PREFIX` to the directory containing `eng.traineddata` if needed.
Native PDF text is preferred; only pages without text are rendered for OCR.
Pages with a native page number but scanned body, or mixed image/text pages, can
still lose content. Sparse-page warnings help reveal this; OCR such pages with a
separate tool if necessary. Check names, numbers, tables and equations carefully.
The **Use this file for cited answers instead** shortcut selects the original file
in Teach Grove and still requires **Add material**; that library import does not
use the preparation OCR checkbox. Use an already-OCRed PDF for scanned-library
imports, or the existing `books.py --ocr` CLI workflow.

For scripted extraction without changing model weights:

```sh
.venv/bin/python training_data.py manual.pdf reviewed-dataset.json
# Optional: --ocr, --layout, --keep-headers, --rejoin
```

The JSON contains plaintext `content`, `validation`, and the quality report; keep
it private. The CLI refuses to overwrite output and enforces text/page limits,
but does not add the dashboard worker's memory/CPU/wall-clock isolation. Existing
`tiny.py` workflows can use `--eval-every 100 --patience 3 --validation heldout.txt
--best best.npz`; early stopping requires separate validation text. Patience and
best-loss tracking restart for each invocation, including resume.

## Set up a chat model in Grove

In **Conversation settings → Install a chat model**, choose a stock Qwen2.5 option, owner-steerable Dolphin 3.0, or a third-party abliterated Qwen coding variant and explicitly approve the download. Nothing is selected or downloaded automatically. Sizes are approximate; model tags can change upstream. Larger models may improve general reasoning, coding and writing, but none is guaranteed correct. Available RAM, context length, CPU/GPU and runtime affect speed and whether a model can load; **disk space is not RAM**.

| Option | Ollama tag | Approximate model download | Conservative available RAM starting point |
|---|---|---:|---|
| Compact | `qwen2.5:0.5b` | 400 MB | Low-memory devices, including Pi 4/5; limited quality |
| Standard | `qwen2.5:1.5b` | 1 GB | More than compact; may still be slow on Pi |
| Capable | `qwen2.5:3b` | 2 GB | Roughly 4–6 GiB |
| Advanced | `qwen2.5:7b` | 4.7 GB | Roughly 8–12 GiB |
| Large | `qwen2.5:14b` | 9 GB | Roughly 16–24 GiB; likely unsuitable for a typical Pi |
| Dolphin 3.0 8B (owner-steerable) | `dolphin3:8b` | 4.9 GB | Roughly 8–12 GiB |
| Qwen2.5-Coder 7B (abliterated) | `huihui_ai/qwen2.5-coder-abliterate:7b` | 4.7 GB | Roughly 8–12 GiB |
| Qwen2.5-Coder 14B (abliterated) | `huihui_ai/qwen2.5-coder-abliterate:14b` | 9 GB | Roughly 16–24 GiB |
| Qwen3-Coder 30B (abliterated) | `huihui_ai/qwen3-coder-abliterated:30b` | 19 GB | Roughly 24–32 GiB; 30.5B total / 3.3B active parameters; unsuitable for a typical Pi |

Grove downloads and installs its own pinned Ollama runtime for **Linux x86-64 and ARM64**; Windows and macOS are not supported by this installer. The runtime download is about 2 GB. A new runtime needs at least 13 GiB free, plus model headroom (14/15/16/19/24 GiB total for compact/standard/capable/advanced/large; 19/19/24/36 GiB for Dolphin 8B, Qwen2.5-Coder 7B/14B and Qwen3-Coder 30B respectively). If the runtime is already installed, setup checks only the selected model's headroom (6/6/11/23 GiB for those four options). The runtime is installed under `grove-data/ollama-runtime` without administrator privileges or system service changes; Grove starts and stops its own runtime. Its version is pinned and requires a Grove update to receive runtime updates. The downloaded release is checked against a pinned SHA-256 before extraction.

To put managed runtime and model files on an external disk, set `GROVE_OLLAMA_ROOT` to an **existing writable absolute directory** before starting Grove, for example `export GROVE_OLLAMA_ROOT=/media/your-user/grove-ollama` (create and mount that directory first). If Grove runs as a service, set it in that service's environment. Grove then uses `ollama-runtime/` and `ollama-models/` below it; it does not move existing files or discover disks. Keep the same location across restarts and model setup; if you switch locations, rerun setup to download the desired models there. Registration stays private under `grove-data/`; workspace data, indexes and autonomy evidence are not moved. If an Ollama service is already listening on local port 11434, Grove uses that service instead and does not install or relocate it; its own `OLLAMA_MODELS`/storage configuration controls model files. Grove cannot inspect that service's disk usage.

The stock Qwen2.5 options are instruction-tuned, **not uncensored**: Qwen’s [technical report](https://arxiv.org/html/2412.15115#S4.SS3) describes safety-related preference training, and a model can refuse even a benign request. The 3B tag is listed under the Qwen Research License; the other four stock sizes are listed under Apache 2.0. The official [Dolphin 3.0 8B](https://ollama.com/library/dolphin3:8b) is owner-steerable (Llama 3.1 Community License); it is not described as weight-level abliterated and can still refuse. The third-party [Qwen2.5-Coder 7B](https://ollama.com/huihui_ai/qwen2.5-coder-abliterate:7b), [14B](https://ollama.com/huihui_ai/qwen2.5-coder-abliterate:14b) and [Qwen3-Coder 30B](https://ollama.com/huihui_ai/qwen3-coder-abliterated:30b) are advertised as abliterated to reduce refusals; their Ollama tags list Apache 2.0. They are not a guarantee of zero refusals, safe output or coding quality. Grove supplies its own policy separately, and model refusal or approval never overrides Grove’s owner controls. See [model safety and Grove-native coding skills](docs/CODING_SKILLS.md), the [Qwen2.5 model page](https://ollama.com/library/qwen2.5), and the [Ollama project](https://github.com/ollama/ollama). Grove registers a model only after Ollama reports success and selects it after setup completes. You can reselect it in **Chat option**. For autonomous coding, explicitly set `improvement.json`'s `model` to the installed name (for example `Grove Chat · Qwen2.5-Coder 7B abliterated`); installing a model does not enable autonomy or deploy changes. Setup shows runtime and model progress when Ollama supplies it (model progress is for the current layer, not overall). If status polling fails, choose **Reconnect** to check the same job; the same tab can also reconnect after a reload. Cancellation can leave partial files or race with completion. Interrupted runtime downloads are cleaned on the next attempt, while Ollama may retain partial model data. Setup is disabled in shared preview. Workspace backups do not include these models or runtime files. Use `/coach models` for memory-based advice and `growth_benchmark.py --model "Grove Chat · advanced"` for fixed opt-in probes, not a general intelligence score.

### Auto model selection (opt-in)

Open **Conversation settings → Auto model selection**. Choose up to eight already configured models, select a default, optionally assign coding, research and writing models, then enable Auto and select **Auto** in **Chat option**. Nothing is downloaded or selected automatically before you opt in. Built-in tools still handle supported requests; Auto is for ordinary live chat, not autonomous work or explicit model-based tools such as code drafting. The terminal also accepts `/model Auto` after dashboard setup.

Grove uses task keywords and recent conversation to choose the initial model; it does not run a separate quality judge or promise that the selected model is better. With handoff enabled, it can switch once when a model explicitly signals that it cannot handle the task, returns no answer, or fails safely. Generic safety refusals are not treated as a request to switch. Ollama and local GGUF detect the handoff signal while generating; closed Markdown examples are not treated as handoffs. Cluster jobs are durable and only hand off after a completed response or a safe failure, never by replaying an uncertain remote job. The fallback receives the same bounded conversation history and up to 1,000 characters of untrusted partial draft when available. Chat shows the selection reason, model names and any bounded handoff explanation; route details remain in that workspace’s history. Short follow-ups such as “why?” or “give an example” stay with the previous Auto model when the topic matches; explicit topic changes reset that preference. History is still session-scoped, bounded and stored locally; it is not model training. Manual model choices remain unchanged.

Cluster models are excluded unless you separately enable **Allow configured cluster models** and explicitly allow them in the list. A cluster-selected request can fall back only to another explicitly allowed cluster model, never silently to local inference. When selected, cluster models receive the current question and bounded history; do not enable this for conversations you cannot share with those workers. Shared preview disables Auto settings and inference. Settings are stored locally in `grove-data/chat-routing.json`, separate from owner `settings.json` and workspace backups; upgrades retain that data. Route labels are local history metadata and are not exported in workspace backups.

## Write long documents (local dashboard)

Select **Write a document** and a configured Ollama or GGUF chat model. Enter continuity notes and instructions, then generate a passage. Review or edit it and explicitly add it to the document; repeat to build scenes or chapters. You can also type directly or open a UTF-8 text file. No model is included, and small built-in Grove models and Local tools do not support this feature.



**Optional browser recovery:** expand **Browser draft recovery** and explicitly
enable it for the current workspace. After one second without edits, Grove
stores the document, notes, instructions and pending passage in browser-local
plaintext; closing the editor or leaving the page also attempts a save. Nothing
is restored automatically: reopen Writing and choose **Restore recovery draft**.
A saved draft awaiting your decision is not overwritten by new edits. Restoring
into a nonempty editor requires confirmation. Recovery is separate from server
chat history, training data, workspace backups and downloaded writing projects.

Anyone using the same browser profile/origin may access this text. **Delete
recovery copy** removes the current workspace's browser copy and turns recovery
off, without clearing editor text or downloads. Clearing conversation memory
alone does not delete browser recovery. Copies are scoped by workspace name,
which is not an access-control mechanism. Storage denial/full quota, browser
cleanup, crashes before saving, private browsing, or multiple tabs editing the
same workspace can lose or overwrite recovery data. Keep verified downloads.
Recovery accepts up to 500,000 document characters and 1 MiB UTF-8, plus the
existing notes/instruction/passage limits. Oversized edits leave the previous
copy unchanged and show a warning. Switching writing workspaces requires
confirmation before clearing nonempty editor content; an in-flight writing
operation must finish before the editor can switch.

The editor is **not automatically saved by default**. Download a project backup regularly, verify the download, and reopen its JSON file to restore the document, continuity notes, instructions and pending passage. Downloading text exports only the document. The browser may warn before leaving; warnings and downloads are not guaranteed. Project files and text exports are not included in Grove workspace backups. The editor is limited to 500,000 characters; appending also checks a 1 MiB UTF-8 limit, and imports are limited to 8 MiB. Split longer works into separate projects.

Each generation requires confirmation and sends only the instructions (up to 300 UTF-8 bytes), notes (up to 500 bytes), and a selectable ending of the document (0–1,000 bytes) to the selected model. The GGUF path has a smaller 600-byte combined serialized prompt limit and a 256-token response budget; Ollama uses 512 output tokens. The passage can end abruptly, repeat content or contradict earlier chapters; the model does not see the entire manuscript. Maintain and revise continuity notes yourself, verify output, and use multiple passages for longer chapters. A model endpoint or its logs may retain what you send. Writing generation is disabled in shared preview.

## Build with Grove (local dashboard)

This optional tool drafts up to eight UTF-8 files together, using a configured Ollama or GGUF chat model. Small built-in Grove models and Local tools are not supported for code drafting. Quality depends on the model: drafts may be incomplete, insecure, or wrong. No model is included or installed by this feature.

1. On the Grove host, choose an existing directory controlled by trusted users. For example, `mkdir -p "$HOME/grove-projects"`. Back up any existing projects first. The dashboard process needs permission to read and write it.
2. Start the local dashboard with `GROVE_PROJECT_ROOT="$HOME/grove-projects" .venv/bin/python dashboard.py`, or set **Coding workspace folder** in the dashboard (Conversation settings → JSON config files → App settings) and restart Grove — no script or service-unit editing needed. To use the systemd service with the environment variable, add `Environment=GROVE_PROJECT_ROOT=/absolute/path/to/projects` under `[Service]` with `systemctl --user edit grove.service`, then restart the service. Without this configuration the feature is disabled. It is always disabled in `--preview`.
3. Configure and select an installed Ollama or GGUF chat model (see [Ollama setup](#optional-ollama-chat-v088)). Open **Build an app**, list project files, enter one to eight target paths (one per line), optionally enter up to eight existing reference paths, and describe the change. Only the chosen targets and references are sent to the model; listing files does not automatically send their contents. The total selected file text is limited to 16 KiB for multi-file drafts (12 KiB for one file).
4. Review each diff and complete file. You can edit the draft and choose **Update review from my edits**, or ask Grove to revise the reviewed draft of that one file. Both produce a new diff and require fresh approval; neither saves a file. Other proposed files are not sent to the model during a revision. Python and JSON receive syntax checks only; other files are not checked. Syntax checks do not establish security or correctness. Approve or discard each file separately. **Files are saved individually, not atomically as a group; already saved files are not rolled back** if a later file fails or is discarded. Reviewed proposals expire after 15 minutes and are lost when the dashboard server restarts. The same browser tab can reconnect them after a page reload while the server remains running; it stores opaque draft references and the workspace name in session storage, not draft contents. If storage is unavailable, the tab is closed, a draft response never arrived, or references expire, recovery may fail; check the project before retrying an uncertain save. Unsubmitted editor edits are not retained, and browser unload warnings are best effort. File changes are not included in workspace backups.

### Inspect a project file

In **Build an app**, open **Inspect a file (read-only)**, enter a saved path inside the configured project folder and choose **Inspect saved file**. Grove does not run the file. It reports common file signatures, Python imports and definitions (when the complete source is at most 64 KiB), heuristic JavaScript import/export lines, JSON top-level keys, ELF header and section metadata, PE header metadata, and ZIP directory entries. This is limited static inspection—not disassembly, decompilation, malware detection, or proof of runtime behavior. File names and other metadata can be misleading. Use it only on files you are permitted to inspect.

The inspector reads at most the first 256 KiB for text and strings. ELF section tables are limited to 2,048 entries and 512 KiB, with section-name data limited to 256 KiB; ZIP directories are limited to 5,000 entries and 4 MiB. Lists are truncated for display. ZIP members are never extracted or decompressed; ZIP64 and multi-disk archives are not supported. The existing path, link, and trusted-local-user restrictions also apply. Changes during inspection are checked on a best-effort basis, not locked against concurrent writers.

Readable binary strings and up to 12 KiB of text source are **off by default** and may contain secrets. They appear in the report only when selected before inspecting. Nothing is sent to a model until you choose **Ask Grove to explain** and confirm; the entire displayed report is sent to the selected Ollama or GGUF model, which may use a remote provider. The explanation is a model-generated interpretation and can be wrong or influenced by file contents. The explanation cannot directly change or run the file.

### Optional approved Python tests

An administrator can opt in by installing Docker with its local Unix socket at `/var/run/docker.sock` and setting `GROVE_CODE_TEST_IMAGE` to a **trusted, locally installed image with `python3`**, for example `GROVE_CODE_TEST_IMAGE=your-preinstalled-python-image:tag`. The feature does not download images or packages and will fail if the image is absent. Configure this setting in the dashboard App settings (**Code test container image**) or as an environment variable alongside `GROVE_PROJECT_ROOT`, and restart the dashboard. **Test saved project** runs Python `unittest` discovery on a temporary copy of saved files. **Test pending drafts** overlays every pending proposal on that copy without saving any of them; it asks for confirmation and lists all draft paths, including files not yet individually reviewed. Update the review from any unsaved editor changes first. If a target has changed since drafting, testing is refused. Results describe only the snapshot tested; they do not guarantee later files are unchanged. It does not run arbitrary model-selected commands or start app servers. Zero discovered tests is reported as a failure. Third-party dependencies must already be in the image.

Visible regular files are copied, at most 200 files and 2 MiB total; the run fails if a copied file is not UTF-8 or exceeds 128 KiB; hidden files, links, `node_modules`, `venv`, `build`, `dist`, and `__pycache__` are excluded, and drafts inside excluded folders cannot be tested. The copy is mounted read-only; temporary writes go to a bounded container `/tmp`. The container has no network, drops Linux capabilities, uses an unprivileged UID, has CPU, memory and process limits, a 25-second test watchdog, and a 64 KiB output limit. Results are displayed in the dashboard. Docker shares the host kernel and is **not a perfect security boundary**; use trusted projects and images, keep Docker updated, and do not expose its daemon. No test or app is run automatically. This feature does not constitute a general-purpose sandbox.

The request and selected files are sent to the model (an Ollama tag may use a remote provider). Paths beginning with a dot, symbolic links, hard-linked files, binary files and files over 128 KiB are rejected for editing. Do not concurrently modify or move project directories while applying changes: the stale-file check is best effort, not a cross-process lock. The directory boundary is not a security sandbox against other local processes. The local dashboard has no per-user authentication, and anyone with access to it can request and approve changes or tests in this shared folder. Keep the dashboard loopback-only and restrict OS access to the folder.

## Commands — standard Python only

```sh
python3 pi_ai.py command 'please turn off the lights'
```

Edit commands.json to teach new examples without retraining. Nearest-example cosine similarity uses words and adjacent word pairs. No overlap returns unknown; partial matches can be wrong. This prints labels only, never executes commands.

## Optional backends

Use Python 3.11 on ARM64 with venv, build-essential and cmake installed. Install only the packages for the modes you need.

```sh
python3 -m venv .venv
. .venv/bin/activate
# Chat
pip install llama-cpp-python
python pi_ai.py chat 'Why is the sky blue?' --model assistant.gguf
# Images
pip install 'numpy<2' pillow tflite-runtime
python pi_ai.py image photo.jpg --model classifier.tflite --labels labels.txt
```

Supply weights separately. For Pi 4/5 try Qwen2.5-0.5B-Instruct Q4_K_M GGUF with embedded chat template. Chat defaults to single-turn; add `--policy rules.txt` for your own system prompt if supported. A prompt does not erase behavior learned in training. On low-memory boards start with commands only.

For photos use a quantized MobileNet classifier expecting raw RGB bytes (NHWC, center crop), with one output vector and matching labels in index order, one per line. No object localization or camera capture.

## Train your own intent model

```sh
python3 train.py commands.json intents.json
python3 pi_ai.py command 'please switch off the lights' --model intents.json
python3 -m unittest
```

Training needs only Python's standard library. Add labeled phrases in commands.json and choose a new output filename each time (existing files are protected). The trainer fits multinomial naive Bayes with uniform class priors and add-one smoothing over words and adjacent word pairs. The runtime ignores unseen features and returns unknown for ties or no known features. Shared words alone can still produce a wrong prediction. Evaluate with separate examples representative of your own speech before relying on it. This model predicts labels only; it doesn't train chat or vision.

## Train a tiny text generator from scratch

In the virtual environment:

```sh
pip install 'numpy<2'
python tiny.py example.txt demo.npz --steps 1500 --width 32 --context 32
python pi_ai.py complete 'User: Hello' --model demo.npz
python -m unittest
```

This is separate from GGUF chat. A single causal attention head and feed-forward layer learn next-character prediction with Adam. Replace example.txt with your own UTF-8 corpus and use a fresh output filename. The NPZ stores float32 inference weights and the character vocabulary, not optimizer state. Prompts must use known characters. Completion samples 120 tokens, using the last context window. Attention memory grows quadratically with context. The example is deliberately small enough to memorize; it demonstrates training, not general question answering. Avoid private training data because completions can repeat it verbatim.

### Multi-head attention and compact storage

```sh
python tiny.py example.txt compact.npz --heads 4 --int8
python pi_ai.py complete 'User: Hello' --model compact.npz
```

`--heads` defaults to 1 and must divide `--width`. More heads split the same embedding width but increase attention score memory in proportion to head count. Older archives without head metadata use one head. `--int8` rounds each trained weight matrix using its own symmetric scale. This saves disk space only: loading restores float32 arrays, not integer inference. Omit the flag to preserve full precision.

### Continue training

```sh
python tiny.py example.txt first.npz --steps 500 --checkpoint state.npz
python tiny.py example.txt next.npz --steps 250 --checkpoint state.npz --resume
```

Steps are additional (750 total here). Keep corpus, width, context and heads unchanged. Use a fresh inference output each time. Every 500 steps and at completion, the checkpoint is atomically replaced with full precision weights, Adam moments, step and random state, even with `--int8`. Resume from the checkpoint, not the inference output.

### Optional GGUF chat history

```sh
python pi_ai.py chat 'My project is called Finch.' --model assistant.gguf --memory chat.db --session workshop
python pi_ai.py chat 'What is my project called?' --model assistant.gguf --memory chat.db --session workshop
```

Add `--policy style.txt` on each invocation for your own system prompt. SQLite retains all completed turns in plaintext until deleted. Keep the file private. Remove the database when idle to discard all sessions. Only the newest six pairs that fit an estimated token budget are included, newest prioritized. Use different session names for separate conversations. This is context replay, not model training, and does not affect tiny.py completion.

### Measure performance on the Pi

```sh
python pi_ai.py hardware
OPENBLAS_NUM_THREADS=1 python pi_ai.py benchmark Hello --model compact.npz --length 1000
python pi_ai.py interactive --model compact.npz --length 80
```

Hardware suggestions use available Linux RAM, not measured throughput. Benchmark uses greedy token decoding, measures import plus model load separately from generation, and reports process peak RSS in KiB on Linux. Compare thread settings on the same device. Interactive mode accepts one independent prompt per line until EOF (Ctrl-D), keeping weights resident. Both modes use tiny.py archives only. The single-layer decoder computes just the final query and caches keys and values until the window slides; absolute positions then require rebuilding them. Attention scores use linear rather than quadratic space during decoding.

## Language experiments

```sh
python tiny.py example.txt stacked.npz --heads 2 --layers 2 --merges 8 --int8
python pi_ai.py complete Hello --model stacked.npz --temperature .7 --top-k 10 --top-p .9 --length 40
```

The corpus may also be a directory of UTF-8 `.txt` files, loaded recursively in sorted order into RAM. `--merges` learns up to that many repeated adjacent token merges over characters (not raw bytes). Keep merges and layers unchanged on resume. `--validation separate.txt` reports final pre-quantization mean next-token loss on separate text with known characters. Compare losses only with the same tokenizer. Stacked models normalize inputs per block and cache each layer until the window slides. Intermediate layers require quadratic attention space during full window rebuilds. Length and benchmark throughput count tokens, not characters. Temperature zero is greedy. For GGUF personality profiles use `--policy` with different text files.

## Modern training options

```sh
python tiny.py example.txt tuned.npz --qk-norm --relu2 --warmdown .8 --weight-decay .1 --learning-rate .006
```

`--qk-norm` RMS-normalizes the queries and keys of each head and sharpens both by 1.2, `--relu2` swaps the tanh MLP for a squared ReLU, and `--embed-norm` normalizes token embeddings before the blocks. `--scaled-init` uses wider embeddings, a tiny output head, uniform projections and zeroed residual writes. These follow the model and initialization choices in [nanochat](https://github.com/karpathy/nanochat) (`nanochat/gpt.py`, MIT).

`--warmdown .8` decays the learning rate linearly over the last 80% of the run to `--final-lr-frac`, and `--weight-decay .1` adds decoupled decay on a cosine schedule. Both scale with `--horizon`, which defaults to the steps of this invocation and is stored in the checkpoint, so a resume finishes the same schedule instead of stretching it. Pass `--horizon` explicitly to interrupt and resume a run and still match one uninterrupted run.

`--muon` moves every 2D matrix to Muon: Nesterov momentum, a Polar Express orthogonalized update with factored second moments, and cautious decay, with embeddings and the head left in AdamW. It is opt-in because it needs about three times the compute per step in NumPy and did not beat the tuned AdamW recipe below on CPU at these sizes.

Measured validation loss, three corpus crops, width 64, two layers, context 64, 800 steps, same tokenizer:

| Recipe | Loss | Seconds |
| --- | --- | --- |
| default, `--learning-rate .003` | 2.660 | 2.4 |
| `--qk-norm --relu2 --warmdown .8 --weight-decay .1 --learning-rate .006` | 2.437 | 2.7 |
| the same with `--muon --learning-rate .02` | 2.482 | 7.4 |

The gap widened to 11% at width 128 with three layers and narrowed to 3% at width 32 with one layer. Without the flags every result stays bit-identical to before, and archived flags travel in the NPZ so `pi_ai.py` and the dashboard rebuild the same graph.

## Offline voice and still camera (optional, Raspberry Pi OS Bookworm)

Install `alsa-utils`, `espeak-ng` and `rpicam-apps` with apt as needed. For microphone input install `pip install vosk` in the environment and unpack a compatible Vosk language model locally. Configure ALSA default capture for 16 kHz mono PCM and default playback. Camera classification needs the image backend, weights and labels described above.

```sh
python pi_ai.py command --listen ./vosk-model --seconds 4 --speak
python pi_ai.py chat --listen ./vosk-model --model assistant.gguf --speak --policy style.txt
python pi_ai.py camera --model classifier.tflite --labels labels.txt --speak
```

`--listen` replaces typed input for one command, chat or completion. Recording starts immediately for 1–30 seconds; audio stays in memory. Chat transcripts persist only if memory is enabled. Camera captures one temporary JPEG and deletes it after classification. No continuous monitoring. `--speak` uses eSpeak NG for these one-shot modes and image labels. Device tests mock external programs and models; verify physical peripherals separately.

## Grove assistant and dashboard

### CPU responsiveness

The dashboard defaults BLAS and OpenMP thread counts to one if the corresponding environment variables are unset. This can reduce thread oversubscription on CPU-only devices; it is not guaranteed to be fastest for every model. Set `OPENBLAS_NUM_THREADS`, `OMP_NUM_THREADS`, `MKL_NUM_THREADS` or `NUMEXPR_NUM_THREADS` before launching to override the relevant default. Native Grove uses OpenMP; NumPy's backend determines which BLAS variable applies. Restart the dashboard after changing these settings.

Training, book imports, indexing, evaluation and analysis workers run at lower CPU priority (nice increment 10 on Linux) so interactive work can compete for CPU. Set `GROVE_BACKGROUND_NICE=0` to disable the adjustment or choose an increment from 0 to 19. Scheduling priorities are best-effort, do not reserve a CPU, and can increase background-job completion time. Job status and cancellation do not wait for a running inference, but session operations receive a busy response until the assistant is free. Browser status polling is coalesced and reduced while the tab is hidden.

Measure on your target device rather than assuming a speedup. For native models, rebuild with `./install.sh`, then compare warm latency with `python benchmark_native.py models/finch.grove Hello --threads 1 2 4 --length 64`. Compare CPU load and response times with and without background jobs; thermal throttling and model size matter.

From the repository root on Pi OS with python3-venv installed, run `./install.sh` (needs internet for pip), then `.venv/bin/python dashboard.py`. Open http://127.0.0.1:8080 on the Pi. Alternatively `./install.sh --service` enables a systemd user service at login; stop with `systemctl --user disable --now grove.service`. Keep it loopback-only: no authentication, shared plaintext assistant.db. Do not expose to a network. `--preview` is for disposable demos, with separate preview.db and no peripherals. It binds all interfaces and requires `GROVE_PREVIEW_TOKEN` in the server environment. Use a strong random password, connect through HTTPS, and sign in as `grove` with that password (HTTP Basic authentication). Do not put credentials or personal data in a shared preview. HTTPS and network restrictions must be supplied by a trusted proxy; direct HTTP exposes the password. Preview sessions are shared, not per-user isolation.

Edit settings.json and restart. Add named paths to `models`, e.g. `{"Tiny":"compact.npz","Chat":"assistant.gguf"}`. Only configured files appear. Profiles supply a GGUF system prompt or a tiny model prefix (can be truncated by context). The tiny model needs known input characters. The last six pairs are replayed per session. Try `recall`, `current time`, or a keyword from `knowledge`. Local tools needs no weights. To monitor training, run `.venv/bin/python -u tiny.py example.txt new.npz > training.log` separately. Dashboard shows the latest log line, not a job scheduler.

### Terminal console

Run `.venv/bin/python assistant.py` for local tools, or
`.venv/bin/python assistant.py --model Tiny --session default` after configuring Tiny.
Interactive terminals show the active session/model/profile, labeled answers,
routing and elapsed request time. There is no animation, polling loop, new UI
dependency, or console-written history file. Existing chat history still uses
`assistant.db`.

- `/help` lists console controls; `/models` and `/profiles` list valid selections.
- `/model NAME`, `/profile NAME`, and `/session NAME` switch without restarting.
  Names may contain spaces; switching sessions does not erase history.
- `/status` shows current selections and the loaded local model.
- `/release` releases local inference and cached speech models, not model files,
  history, or Ollama's resident models. The next local inference reloads as needed.
- `/exit`, `/quit`, Ctrl-D or Ctrl-C close the console and release local inference.
  Blank lines are ignored; ordinary assistant commands still pass through.

`--plain` removes the banner, colors and answer decorations. Redirected input or
output automatically uses quiet plain output without prompts. `NO_COLOR` or
`TERM=dumb` disables color while retaining the interactive layout. Answers keep
their original line breaks and indentation; terminal control sequences in
responses are removed. Voice wake mode retains its existing presentation.

 Set `vosk` to a model directory, `speaker` to true, `camera` to a TFLite path and `labels` to its labels file to enable corresponding controls. See optional dependencies above. `--wake 'hey grove'` in assistant.py continuously records five-second chunks and requires that spoken prefix plus command in the same chunk; Ctrl-C stops. Not an always-on low-power detector. Say “hey grove camera” for a single classification. For an optional resistor-protected LED only, install gpiozero with an appropriate Pi backend and set `led_pin` to its BCM number. Only normalized “lights on” and “lights off” trigger output. Leave null to disable. Hardware settings are shared by local sessions.

### Teach and retrieve without retraining

In Grove or the terminal, enter `/teach project name = Finch`, then `project name`. Questions match exactly ignoring case. Repeat `/teach` to replace a fact. `/forget project name` removes the lookup but not earlier chat messages; Clear memory removes both for this session. These are plaintext session records, not model updates.

For local document search, place trusted UTF-8 `.md` or `.txt` files in a dedicated folder and run `python knowledge.py documents/` from the project root. Requires SQLite FTS5. Re-run after changes to replace the index. Use `/search battery wiring` in chat to retrieve up to three ranked passages with filenames. This matches words, not semantic embeddings. The shared `knowledge.db` stores document text separately from chat; clearing a session does not delete the index. The preview searches its own shared studio uploads, not the local CLI index.

## Model studio

Launch dashboard.py and open **Model studio**. Paste training data or load one UTF-8 file; empty input uses example.txt. New run replaces the working checkpoint, not exported models. Resume adds steps using the saved corpus and dimensions. Stop terminates the worker; only steps through the last checkpoint (every 500 steps and at completion) are recoverable. The loss plot shows sampled training loss, not held-out accuracy. Select a completed version and Use model to switch back, or Export NPZ to download its INT8 archive. Finished jobs are recovered on the next status check after a dashboard restart. An operating-system lock prevents a second trainer from replacing an active job’s corpus or checkpoint. A restarted dashboard reports that job as running, but cannot stop a trainer started by another dashboard process. Failed or interrupted jobs are not promoted; inspect the training log and resume from a checkpoint where appropriate. Files live under grove-data/; back up this directory before moving devices. Saved profiles are dashboard-specific. Dashboard uploads accept requests up to 16 MiB; start small since training is in RAM.

Index file imports a .txt or .md into the shared dashboard library, replacing a document of the same name. Dashboard indexing runs in a cancellable worker sharing the analysis-job slot with comparison and library-search training. It stages the document and index before publication, and a journal repairs an interrupted publication when the dashboard restarts; cancellation during publication can still complete the import. Do not edit the document directory externally during indexing. Ordinary questions with matching keywords can now return ranked verbatim extracts with filenames before falling back to generation. `/search` retrieves longer passages. This is lexical retrieval, not semantic synthesis. The dashboard also reads the existing CLI index. Chat history clearing does not erase documents, training files or profiles. The preview uses separate shared preview-data/ storage, 8 KiB requests, fixed example dimensions and up to 2,000 steps per run; use sample data only. The server allows up to eight concurrent connections and two book uploads. Book processing, model evaluation, document indexing, comparisons and library-search training run in cancellable subprocesses. Status and job controls remain available during inference. The resident assistant and session mutations are serialized; competing requests receive a busy response instead of queuing indefinitely. Studio actions use a separate lock and some may still block one another. Idle connections time out after 10 seconds, headers after 15 seconds and request bodies after 120 seconds.

## Experimental training and native projections (CLI)

```sh
python tiny.py example.txt modern.npz --modern --heads 4 --layers 2 --clip 1 --warmup 100 --int8
g++ -std=c++17 -O3 -fPIC -shared native.cpp -o grove.so
python -m unittest
OPENBLAS_NUM_THREADS=1 python pi_ai.py benchmark Hello --length 500 --model modern.npz
OPENBLAS_NUM_THREADS=1 python pi_ai.py benchmark Hello --length 500 --model modern.npz --native
```

`--modern` switches every block to gain-free RMS normalization and SwiGLU. `--clip` caps the global gradient norm; `--warmup` linearly ramps the learning rate to 0.003 over this many steps. Repeat these settings on resume. Older exports and default training retain the original architecture.

Build on the target device. Native mode in `complete`, `benchmark` and `interactive` uses the shared C++ kernel for INT8 projection weights, quantizing activations per row with int32 accumulation; embeddings, attention and caches remain float32. This can change predictions. ARM NEON is selected at compile time where available. Python calls into the library per projection and this can be slower than NumPy, particularly on small models. Compare repeated runs on your device before using it. Default inference remains NumPy. No ARM benchmark yet.

### Rotary embeddings and grouped-query attention

```sh
python tiny.py example.txt rotary.npz --modern --rope --width 32 --heads 4 --kv-heads 1 --layers 2 --context 64 --int8
g++ -std=c++17 -O3 -fPIC -shared native.cpp -o grove.so
python pi_ai.py benchmark Hello --model rotary.npz --native
```

Rebuild the shared library after updating: native mode now includes C++ causal attention, with one temporary float score row rather than a full attention matrix. The rest of decoding still uses Python. RoPE rotates query/key channel pairs, requiring even width per head. `--kv-heads` must divide `--heads` and defaults to the same number. One KV head for four queries uses one quarter of the KV buffer, not one quarter of total RAM. Repeat architecture flags on resume. These are CLI training options; inference detects them from the archive. Existing learned-position archives remain supported. Sliding past the context still rebuilds the cache so deeper layers cannot retain information from discarded tokens. Training still uses a full attention matrix; test larger contexts incrementally.

## Standalone decoder (64-bit little-endian Linux)

```sh
# Build on the target Pi; the binary does not require Python or grove.so.
g++ -O3 -std=c++17 grove.cpp native.cpp -o grove
# Convert once on a machine with NumPy, or select Native in Model studio.
python convert.py rotary.npz rotary.grove
./grove rotary.grove 'Hello' 120 0
```

Arguments: model, nonempty prompt, optional token count and temperature (zero for greedy). Output includes the prompt. Use your own trusted Grove exports. GROVE001 stores a UTF-8 vocabulary and BPE pairs, float embeddings, and transposed INT8 projections with per-matrix scales. Float NPZ weights are quantized during conversion. It supports learned positions or RoPE, grouped keys/values and both feed-forward types. It does not run GGUF, train, or read chat history. Copy only the .grove model to the Pi and compile the executable there. Cache rebuilds after the window fills can dominate longer generations.

Local Model studio offers Nano, Micro, Lite and Standard architecture presets and custom KV heads, rotary and RMS/SwiGLU switches. Resume uses saved architecture. Estimates assume the requested context and maximum requested vocabulary; actual dimensions can be smaller after training. KV and attention figures are components, not total process memory. The hosted preview still trains fixed example dimensions.

## Deploy the resident worker

On 64-bit Raspberry Pi OS install `build-essential` and `python3-venv`, then run `./install.sh` from the checkout. This now builds `grove` and `grove.so` when g++ is installed. Copy trusted `.grove` archives into `models/` before starting `dashboard.py` or `assistant.py`. Files are discovered on startup, e.g. `models/finch.grove` becomes `Native · finch`. Restart an existing service after updating: `systemctl --user restart grove`. The assistant sends independent prompts (including session context) to one resident C++ process, with greedy 64-token completions. Switching inference models releases the previous native worker. `--worker` is reserved for framed binary communication, not an interactive terminal. Use `python3 benchmark_native.py models/finch.grove Hello` to report startup time and five warm requests. The hosted preview doesn't scan local models.

## Prepare and evaluate a dataset

```sh
python3 prepare.py raw-documents/ split/ --percent 10
.venv/bin/python tiny.py split/train.txt evaluated.npz --validation split/validation.txt --steps 1500 --int8
```

Use a fresh output directory outside the source. Each `.txt`/`.md` paragraph separated by a blank line is one record. Each `.jsonl` row is a pair like `{"user":"Hello","assistant":"Hi"}`. Exact duplicate records are removed. A deterministic split keeps all held-out characters in training where possible, so the fraction can be smaller than requested. Review the split for related passages or near-duplicates; the script doesn't detect them. Both files can be loaded separately in Model studio. Validation uses the training tokenizer and needs at least two encoded tokens. The graph samples training-window loss before the update and held-out mean token loss after the update at step 1, every 500 steps and the final step. Validation doesn't update weights. Resume reuses the studio's saved validation file. Compare only runs with matching validation data, tokenizer and context.

## Incremental learning (CLI, Python 3.11+)

```sh
# Optional: export only current /teach entries from one session into your raw dataset.
python3 feedback.py default raw-documents/corrections.jsonl
python3 prepare.py raw-documents/ updated-split/
.venv/bin/python tiny.py updated-split/train.txt updated.npz --base original.npz \
  --validation updated-split/validation.txt --best best.npz --checkpoint tuning.npz \
  --learning-rate 0.0003 --clip 1 --steps 1500
.venv/bin/python compare.py updated-split/validation.txt updated.npz best.npz
```

`--base` takes a Grove inference NPZ, not an optimizer checkpoint or `.grove` binary. It inherits the architecture, context and merge rules instead of building a new model. New characters get new input/output vectors. Existing merges and trained rows are remapped, not relearned. Prefer a float export over an INT8 base. Starting a new corpus resets Adam. To resume the same tuning job repeat the base, corpus and settings with `--resume` and a fresh output name. `--best` needs a fresh path per invocation and saves full-precision inference weights at the lowest sampled validation loss of that invocation; it isn't a resumable checkpoint. Mix representative older data into new training to reduce forgetting. Evaluate on independent, preferably fixed references not used in any training stage. `compare.py` ranks by bits per UTF-8 byte after the first token, lower is better. All models need to recognize the reference characters. Use the same tokenizer and context for directly comparable losses.

## Native performance experiments

```sh
g++ -std=c++17 -O3 -fopenmp grove.cpp native.cpp -o grove
python3 benchmark_native.py models/finch.grove Hello --threads 1 2 4 --length 128
```

The updated installer enables OpenMP in the executable. Without `-fopenmp` it remains single threaded. Projections of at least 262,144 weights can use multiple threads; smaller ones avoid parallel work. Set `OMP_NUM_THREADS` for regular use. INT8 projection bytes are read directly from a read-only file mapping. Do not truncate or edit files while mapped: install a new version under a new name or use atomic replacement and restart the worker. Embeddings and KV buffers still occupy RAM. Window rebuilds skip unused last-layer queries but still recompute deeper context. Reports show peak worker RSS, thermal-zone temperature and available Linux hwmon power readings before and after the requests. Missing sensors give null or empty data. These are snapshots of individual sensors, not measured total-device energy.

## Learning studio and project tools

In Model studio, choose an existing Run under **Start from** to fine-tune it. Base architecture is inherited; the default tuning rate is 0.0003. **Append session corrections** copies `/teach` entries into the editable corpus, not the entire chat. Review the text before training. These copies and trained exports are separate from session memory. Starting a new job resets the working checkpoint. Resume continues that checkpoint instead of using the editor. With validation, successful jobs publish a final INT8 export and a full precision `-best` export. Select a version to see the base, rate and steps, and use **Compare two versions** with the validation file to rank by bits per byte. Comparison runs in a cancellable, resource-limited worker; it shares one analysis-job slot with document indexing and library-search training. Quality-lab evaluation runs in a cancellable worker (one at a time, with CPU and supervisor-enforced wall-clock limits); its reported RSS is the worker’s memory. **Use model** switches the current chat; it does not change the startup default.

Enter `/tools` in the assistant to list project commands. Examples:

```text
/calc (12 + 8) * 3
/plan order components | assemble prototype | test cooling
/tasks
/done 1
/note wiring = GPIO 17 controls the status LED
/read wiring
/remind 2027-01-01 10:00 check temperature
/agenda
/activity
/device
/tool {"name":"calc","argument":"2**8"}
```

Tools execute explicit commands, not generated instructions. Arithmetic uses floating point; plans are ordered lists of steps you supply. Reminders use device local time and appear on the open dashboard until completed; there are no background push notifications. Notes, tasks, reminders and activity are session-scoped SQLite records cleared by Clear memory. The optional `tools` list in settings.json selects which of the new commands are registered (names without `/`); omission registers all. `/device` reads the local hardware report. Camera and LED configuration remain independent.

## Natural language routing

Try “calculate seven times five and list tasks”, “remember that my fan uses GPIO 17”, “what does my fan use?”, “plan to buy parts then assemble”, “complete task one” and “remind me tomorrow at noon to check the battery”. If you omit the time, reply with “in ten minutes” or “at 3 pm” on the next turn. Times use the device clock and minute precision. Parsing uses English patterns, small spoken numbers (zero–twenty) and similarity matching for read-only requests. It isn't general natural language planning. Add lower-case `aliases` mapping exact phrases to slash commands or add `intent_examples` for `tasks`, `agenda`, `activity`, `device` or `tools` in settings.json, then restart. Explicit commands still work.

## Headless voice service (optional)

On the Pi install `alsa-utils` and `espeak-ng`, set `vosk` to an unpacked local Vosk model directory and set `speaker` true for spoken output. Run `./install.sh`, `.venv/bin/python -m pip install vosk`, then `.venv/bin/python voice_service.py` to test in the foreground. Alternatively `./install.sh --voice-service` installs Vosk and enables a separate systemd user service at login. Stop with `systemctl --user disable --now grove-voice`. Restart after edits with `systemctl --user restart grove-voice`. The service can run without the dashboard. Avoid competing for the same ALSA input with the dashboard mic button.

While running, it continuously reads the default microphone at 16 kHz, segments utterances using a configurable RMS threshold and 700 ms silence, and runs Vosk locally on detected segments. Say “hey grove list tasks” or say “hey grove” followed by a separate command ending within eight seconds. This is transcript prefix detection, not a dedicated neural wake-word model. It closes capture during responses and announcements. Audio isn't saved by the service; accepted requests and answers enter the selected session history. Spoken reminders are checked roughly every ten seconds when idle and announced once per process per due item (restarts can repeat them). Without `speaker`, output goes to stdout/the service journal.

Configure `voice_service` in settings.json: `wake`, `model`, `profile`, `session`, `threshold`, eSpeak `voice`, `speed`, `volume`. Optional `button_pin` and `status_pin` are BCM GPIO numbers; install gpiozero and use distinct pins from the command LED. A button connected to ground opens the same eight-second window, and the LED marks the window and response. Leave pins null for audio-only operation. Tune threshold in the deployment environment.

## Project console, device health and recovery

Use the Memory session field as a project name. **Project & memory** opens the current project's tasks, memory editor, search and backup. Changing the session switches workspaces. New dated tasks appear as reminders (device local time); check or uncheck to complete or reopen. Clear memory erases this project's records including preferences. `/summary` shows counts and recent requests, not a generated interpretation. `/history battery` returns the three highest-ranked matching conversations; dashboard search shows up to 20. Ranking uses case-insensitive matching terms, giving more weight to questions and breaking ties by recency. Before generation the assistant retrieves up to two relevant older conversations in addition to the six most recent. Preferences enter the model prompt; small contexts may truncate them. Preferences are not neural training or guaranteed behavior.

**Diagnostics** shows a rolling set of up to 120 browser samples of CPU load, RAM and available temperature, plus the last 60 dashboard request timings (includes routing, excludes voice capture/playback). Server and resident worker memory are process RSS, not isolated model weight size. Local checks detect binaries, device nodes, Python packages and service status; these are not functional tests. The shared preview uses simulated deployment conditions, not the Pi. Use your own installation for private data; project names are not access controls.

```sh
.venv/bin/python diagnostics.py check
# Stop other mic users before sampling the quiet room and normal speech:
.venv/bin/python diagnostics.py calibrate
.venv/bin/python diagnostics.py backup settings-backup.json
.venv/bin/python diagnostics.py restore settings-backup.json
```

Calibration prints a suggested threshold; set `voice_service.threshold` manually. GPIO assignments are shown in diagnostics and edited in settings.json. Configuration restore replaces settings.json; restart affected services. Use trusted files. Configuration backups don't include model archives or studio data.

Download a plaintext JSON project backup from **Backup** and restore into a new name. It includes conversations, taught answers, notes, preferences, tasks/reminders and tool activity. Tasks receive new IDs. Restore is transactional; it does not merge into populated projects. For larger local backups beyond dashboard request limits, use:

```sh
python3 workspace.py backup workshop workshop.json
python3 workspace.py restore workshop-copy workshop.json
```

Protect the exported files. For a complete device migration also copy settings.json, models/, grove-data/ and any separate knowledge index or external model files. For a SQLite database copy, stop writers first. The browser preview is shared and temporary.

## UTF-8 and response-only dialogue training

```sh
.venv/bin/python tiny.py conversations.jsonl dialogue.npz --chat --merges 12 --context 48 --steps 500 --int8
.venv/bin/python pi_ai.py complete Hello --model dialogue.npz --temperature 0
.venv/bin/python convert.py dialogue.npz dialogue.grove
g++ -std=c++17 -O3 -fopenmp grove.cpp native.cpp -o grove
./grove dialogue.grove Hello 64 0
```

`--byte` trains BPE over all 256 UTF-8 bytes on plain text. `--chat` includes byte encoding, three reserved turn boundaries and masked next-token training. Give it one JSON object per line with `user` and `assistant` strings, or `messages` containing complete alternating `role`/`content` pairs as in conversations.jsonl. Reserve U+001D through U+001F for dialogue markers. Pass a single JSONL file directly, not the older `prepare.py` plain-text conversion. If used, `--validation` needs the same format. Only assistant response tokens and their end markers contribute to dialogue loss. Generation stops on role/end markers or the token limit. `complete` and the standalone CLI print the original prompt followed by the new text. Byte decoding replaces malformed or incomplete output sequences with U+FFFD. All normal Unicode inputs can be represented, but language competence depends on training data. New exports use GROVEB01 or GROVEC01; rebuild the executable. Existing GROVE001 models remain supported. Fine-tuning inherits the base tokenizer; don't convert legacy weights by changing the training flag.

## Context-vector retrieval and grounding

```sh
.venv/bin/python knowledge.py documents --semantic
```

The optional index stores 256-dimensional random-indexing vectors built from word co-occurrence in local passages. It combines cosine ranking with FTS5 rank, scans passage vectors per query and uses NumPy. Unlike a pretrained embedding model it cannot infer synonyms absent from the collection. Rebuild without the flag to revert to FTS only. In Model studio the context vectors checkbox applies to each whole library rebuild. Use `/ground question` to supply up to two short passages to a selected model and append the actual retrieved evidence with filenames. Local tools returns excerpts only. Generation can still be inaccurate or ignore evidence, especially with a short context.

## Model quality lab

```sh
.venv/bin/python lab.py dialogue.npz dialogue.grove --suite evaluation.jsonl > quality.json
```

Model studio → Quality lab tests the selected completed NPZ. The CLI also accepts native versions. Tests run greedy model-only completions, not calculator, memory or retrieval tools. The sample suite is a smoke test, not proof of general capability. Each JSONL case has `category`, `prompt`, exact `accept` strings and optional chronological `history` pairs. Outer whitespace is stripped. Reports include case outputs, category totals, device info (CLI), time and process RSS, not model-only RAM. The native benchmark reports request latency instead of estimating throughput from the token cap for early-stopping dialogue models. Use held-out cases and compare quality alongside latency on the target device.

## Grove v0.1 starter models and optional accelerated training

Three small native test models are in `models/`. See [release results](releases/v0.1/README.md) before using them. For the Pi, compile the existing C++ runtime or run `./install.sh`; no PyTorch is needed for inference. Example from the training set:

```sh
./grove models/Grove-Lite-v0.1.grove 'What is RAM?' 32 0
```

For training on a separate computer, use a fresh Python 3.11 environment. Install PyTorch appropriate for your CPU/GPU (tested on CPU with torch 2.6.0). The following commands use the current checkout, a 64-bit Linux machine, g++ and new output paths:

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install 'numpy<2' 'torch==2.6.0'
g++ -O3 -std=c++17 -fopenmp grove.cpp native.cpp -o grove
./reproduce.sh /tmp/grove-reproduction
```

For one model or your own JSONL corpus:

```sh
python foundation.py /tmp/grove-data-v1
python accelerate_grove.py /tmp/grove-data-v1/train.jsonl /tmp/grove-data-v1/validation.jsonl \
    /tmp/my-run --preset micro --epochs 20 --batch 8 --accumulate 2 --threads 1
./grove /tmp/my-run/model.grove Hello 32 0
```

`accelerate_grove.py` is a separate CLI, not the existing NumPy dashboard trainer. It streams one JSONL file or a directory of files, fitting BPE on the first 16,384 formatted training characters only. Keep validation outside the training tree. Individual records are loaded in memory; long records use overlapping windows without scoring any response token twice. `--buffer` controls how many windows can be shuffled at once. Training memory also depends on record length, batch size, context and accumulation group. The progress log estimates time remaining after each reported epoch. Best validation weights are saved as `best.npz`, `compact.npz` and `model.grove`; `training.json` records the settings and loss curves. These are weight exports, not resumable PyTorch optimizer checkpoints. CUDA training is optional via `--device cuda`, with `--amp` for BF16-capable CUDA hardware; neither GPU path was tested here. Copy the native archive to the Pi's `models/` directory and restart the assistant. Do not install the GPU stack on the Pi just to run a `.grove` file.

## Grove v0.2 · improved curriculum and training controls

See [v0.2 results](releases/v0.2/README.md) for raw model versus assistant scores. Build the native executable as above. No PyTorch is required for the included models.

```sh
OMP_NUM_THREADS=1 ./grove models/Grove-Lite-v0.2.grove 'Explain a CPU.' 64 0
python3 lab_hybrid.py models/Grove-Lite-v0.2.grove
```

In the training environment from the v0.1 setup, `./reproduce_v02.sh /tmp/grove-v02` runs the complete new pipeline. Or run one preset:

```sh
python curriculum.py /tmp/curriculum
python accelerate_grove.py /tmp/curriculum/train.jsonl /tmp/curriculum/validation.jsonl /tmp/lite \
  --preset lite --batch 32 --epochs 18 --lr .002 --decay --dropout .1 --patience 4 --checkpoint
```

After an interruption repeat the identical command with `--resume` and keep the output directory (including `best.npz` and `state.pt`). It restores the last completed epoch, not a mid-epoch position. Dataset fingerprints and training settings must match; epochs means total epochs. `--tie` optionally shares embeddings during training and materializes the output projection on export. Epoch reports include learning rate and early-stop status. Keep checkpoints outside Git.

Hybrid routing handles simple arithmetic notation, spoken operators and `/echo`, `/upper`, `/lower`, `/reverse`. `/ground` selects short excerpts for the available prompt budget. The dashboard shows the route and, for rebuilt native workers, the geometric mean greedy token probability excluding the stop marker. This is not a calibrated estimate of factual accuracy. Native model-only evaluation remains independent of the assistant and its tools.

## Grove v0.3 · curriculum, teaching and rolling inference

See [v0.3 model card and results](releases/v0.3/README.md). Build the native engine on the device and try:

```sh
g++ -O3 -std=c++17 -fopenmp grove.cpp native.cpp -o grove
OMP_NUM_THREADS=1 ./grove models/Grove-Lite-v0.3.grove 'In brief, describe a resistor.' 64 0
```

In the optional PyTorch training environment, `./reproduce_v03.sh /tmp/experiment` runs the compact curriculum and all four presets, including Standard (256 wide, six layers, eight query and two KV heads, 512 context). `python curriculum_v3.py /tmp/full --full` writes the larger, arithmetic-heavy corpus. `--bucket` in accelerate_grove.py caches all encoded examples in RAM and groups similar lengths to reduce padding; omit it to keep streaming. The separate probes.jsonl is for testing, not training.

### Optional teacher data

```sh
python teacher_data.py /tmp/import examples.jsonl responses.jsonl
```

Use local JSONL files you supply. Supported fields: `user`/`assistant`, `instruction`/optional `input`/`output`, `prompt`/`response`, or alternating `messages`. The importer writes normalized `train.jsonl` with source hashes, record numbers and optional teacher names, plus `audit.json`. It merges exact duplicate answers for whitespace/case-normalized prompts, reports malformed rows, and retains differing answers for review. The quality hint only reflects echo, low character diversity and conflicts, not factual quality. Review the results and separate validation data before training. No external teacher service is called.

For response-token logit distillation, use an accelerated modern Grove **NPZ** teacher, at least as long-context as the student, for example:

```sh
python accelerate_grove.py /tmp/import/train.jsonl /tmp/heldout.jsonl /tmp/student --preset nano \
  --teacher /tmp/experiment/grove-lite/best.npz --mix .5 --temperature 2 --checkpoint
```

This uses the frozen teacher's tokenizer; `--merges` does not change it. Training mixes hard-label cross entropy and temperature-scaled KL on response targets only. Validation uses hard labels. Keep the same teacher and inputs for resume. `models/*.grove` are deployment artifacts, not training checkpoints.

### Native rolling cache

Rotary models now default to a circular KV cache: the decoder keeps the trained window size, feeds long prompts sequentially and keeps absolute positions as keys are evicted. Positions before the window are byte-identical to the older strict cropped-window rebuild; past the window the output **can differ**, because the same window is attended in a different order and a near-tie can pick a different continuation. Past the window the old rebuild re-encoded every live position for each new token — 40-230x the steady-state cost per token on a x86-64 test host — so the cache is what keeps long answers usable. Set `GROVE_ROLLING=0` to restore the strict rebuild, which is byte-identical to the previous decoder and is what the published strict-window scores were produced with. No cache persists across worker requests. Learned-position models continue using strict windows. Tokenization still materializes the input. For the v0.3 microbenchmark:

```sh
python benchmark_native.py models/Grove-Nano-v0.3.grove "$(python -c "print('#'*62)")" --compare-rolling --length 8
```

This synthetic input fills the 64-token window including role markers. Compare completions as well as times; early stopping can differ. Measure on your own board before selecting a mode.

## Grove v0.4 · accuracy, local reasoning and Pi profiling

Read the [v0.4 model card](releases/v0.4/README.md) before interpreting scores. The 1,000-question synthetic suite is intentionally narrow. Assistant tool matches are not learned neural capabilities. To try it, rebuild `grove` using `sh install.sh`, restart the dashboard and select a v0.4 model. Run the following on your target board:

```sh
python3 pi_profile.py --threads 1 2 4 > pi-results.json
OMP_NUM_THREADS=1 python3 lab_hybrid.py models/Grove-Lite-v0.4.grove
```

On aarch64 the installer targets the build CPU. Native projections use ARM signed byte dot products if enabled by that compiler target and fall back to NEON multiply/accumulate or scalar elsewhere. Rebuild when moving to a different board. `pi_profile.py` compares all v0.4 models on four fixed short prompts and includes outputs for manual inspection.

The shared assistant has additional local handlers for country capitals and codes, numeric comparisons, linear equations, simple arithmetic progressions, explicit series circuits and power calculations, reading named durations, label recall, and command references. Examples: `Solve 5x - 3 = 12`, `Which country has Lima as its capital?`, `Pump A ran for 8 minutes. Pump B ran for 3 minutes. How long did pump B run?`. These are pattern-based, not a general parser. Command references and Python examples are text, not executed. Troubleshooting replies suggest checks, not confirmed diagnoses. The route identifies the source.

### Third-party data

`countries.json` is a reduced offline extract of [GeoNames](https://www.geonames.org/), under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), through [geonamescache](https://github.com/yaph/geonamescache) 3.0.0 (MIT code). The extract retains country names, two-letter codes and nonempty capital names only. Geography conventions and names may vary. Rebuild with `python -m pip install geonamescache==3.0.0` and `python geography.py`. No package or network is needed at runtime. A small table was preferable here to a vector index or a general symbolic library because it supports exact bidirectional lookup without a resident external engine. The external math evaluation uses a local copy of the [GSM8K test set](https://github.com/openai/grade-school-math); source data is not redistributed.

## Read & learn · session reader and neural self-training

Use **Read & learn** below chat, or send `/study Mira built Solis in 2018. Solis is located in Bergen.` in the dashboard or terminal assistant. Ask `Who constructed Solis?`, `What year was Solis built?` or `Where is the project Mira built?`. `/ask question` also searches related sentences for partial matches. `/readings` lists passages. `/unlearn` deletes the current session's passage store and relevance weights. Clear memory removes them along with chat history. Neither operation modifies exported models or datasets. Passage text is stored locally in plaintext, including in chat history. Project history backups are not reader model backups. Use only public example text on the shared preview.

`reader.py` extracts source spans for English definitions, locations, actors, dates, durations, causes and several verb relations. Each new passage automatically generates alternate questions and refits a small pairwise logistic relevance ranker on all session examples. Duplicate text is ignored. The ranker selects among candidate facts, not among arbitrary generated sentences. A simple location join can combine two facts. Replies include source IDs and sentence quotes. Competing top-ranked facts can appear together. Saved corrections take precedence in normal chat. Only explicit study input becomes training data, never model replies. This is not unrestricted language understanding: negation, ambiguity, long passages, arbitrary pronouns, complex narratives and unsupported syntax can produce wrong or missing examples. Check the evidence. Use short passages; training and search currently scan the session collection.

For separate Transformer training, open Studio, **Load learned examples** (replaces the training editor) and train a new dialogue model. Alternatively, run an end-to-end local job with UTF-8 text files:

```sh
OPENBLAS_NUM_THREADS=1 .venv/bin/python self_train.py my-run reading_example.txt --session lesson --db lesson.db
./grove my-run/reader.grove 'Who built Solis?' 64 0
OPENBLAS_NUM_THREADS=1 .venv/bin/python self_train.py next-run more.txt --db lesson.db --session lesson --base my-run/reader.npz
```

Without file arguments this uses the existing session (`assistant.db`, `default` unless changed). Each run uses a fresh output directory, replays the session's generated examples, optionally fine-tunes a chat NPZ, and writes `examples.jsonl`, `reader.npz`, `reader.grove` and `recall.json`. The recall report uses greedy NPZ answers on **training prompts**, not an independent accuracy estimate. Copy a named `.grove` export into `models/` and restart the local dashboard to select it. The session relevance model updates automatically; the larger Transformer job runs separately and never silently changes the active base weights.

## Book library · persistent long-document memory

Open **Book library** below chat, select one or more files and press **Learn books**. Use the same session after restarting. Use public samples only in the shared preview (4 MiB per file and 5 million extracted characters). The local dashboard accepts 256 MiB per file. EPUB and DOCX archive members are additionally limited to 32 MiB uncompressed in preview and 256 MiB locally. Uploading is synchronous, but indexing runs as one cancellable subprocess at a time, with memory and CPU limits and a supervisor-enforced wall-clock limit. Dashboard PDF imports are limited to 500 pages in preview and 2,000 locally. Cancellation can race with completion: check the library afterwards. CLI imports do not have these dashboard subprocess limits. Book, evaluation and analysis job records survive dashboard restarts, and the same browser tab can reconnect after a reload. A detached Linux supervisor keeps the wall-clock limit active; its worker is terminated if the supervisor dies. If it is interrupted, the job reports an interruption and the library should be checked. Service managers may terminate the supervisor when restarting the service. Job metadata and results may contain private data and remain in `grove-data/book-jobs/`, `grove-data/evaluation-jobs/` and `grove-data/analysis-jobs/` (or their preview equivalents), restricted to the local user. Index publication recovery handles process interruption; it does not guarantee recovery after storage or power failure. The oldest inactive records are removed as new jobs exceed the 32-record limit; delete the directories while the dashboard and jobs are stopped to remove them. Use the CLI for larger imports or batches:

```sh
.venv/bin/python books.py --session school textbook.pdf manual.epub notes.md
.venv/bin/python books.py --session school --ask 'How is voltage measured?'
.venv/bin/python books.py --session school --export school-training.jsonl
```

The CLI defaults to `assistant.db` and session `default`; use `--db` to select another database. SQLite with FTS5 is required. Supported sources: UTF-8 TXT/Markdown, text PDFs (`.venv/bin/pip install 'pypdf>=6,<8'` or updated installer), unencrypted UTF-8 EPUB reading order, DOCX body paragraphs. PDF page numbers are physical pages; EPUB sections are spine items, not necessarily chapter numbers. No OCR, image interpretation, layout preservation or DRM support. PDF extraction and compressed archive sections may require significant memory. Check extraction quality before relying on an answer. Keep originals separately.

- `/books` lists IDs, sizes, passage and generated example counts. Identical files are deduplicated per session by SHA-256.
- `/book question` searches all books. `/book 3 question` limits retrieval to book 3. `/passage 3 10` displays the full tenth passage. `/ask question` searches studied facts and library text; ordinary questions can also match automatically. `/ground question` can supply book evidence to the selected model.
- `/removebook 3` deletes that index entry, not prior chat quotes or training exports. Clear memory removes the session library; `/unlearn` applies only to short readings. Project history exports do not back up books. Back up the database with SQLite backup or reimport the originals.

The library retains extracted text even where the pattern-based reader cannot make training pairs. It stores passages of up to 1,600 characters, searches up to 12 ranked candidates, and returns up to three cited excerpts. This is lexical retrieval, not guaranteed comprehension or whole-book synthesis. The model still sees only bounded evidence. CLI `--export` streams supported generated dialogue pairs with source and sentence evidence to a fresh JSONL file for training (e.g. `accelerate_grove.py` with separate validation and without `--bucket`). Review generated examples: they may be incorrect or incomplete. Import does not alter Transformer weights.

### Library navigation and linked evidence

Imported books now have a derived SQLite index. Existing libraries build it on the first relationship or navigation request; allow time on large collections. Removing a book or clearing the session also removes its derived entries. Open **Book library** for shortcuts or use chat:

| Command | Action |
| --- | --- |
| `/outline 1` | List up to 20 sections with passage ranges; `/outline 1 21` continues from section 21. |
| `/digest 1` | Extract up to three representative sentences per section for the first five sections. `/digest 1 2` focuses on section 2. |
| `/connect Where is the project Mira built?` | Follow builder → project → location across books in this session, citing both passages. |
| `/timeline` | List up to 30 dated creation events in year order; optionally append a subject name. |
| `/conflicts` | Show up to ten subject/relation pairs with differing values. `/conflicts Solis` limits the search to Solis. |

Try importing two files containing “Mira built Solis in 1911.” and “Solis is located in Bergen.” Unscoped `/book` and natural questions also consult supported relationships. `/book 1 question` stays inside book 1. Search expands a small English synonym list (e.g. car/automobile); this is not a general embedding model. Locations, creators, dates and resources are extracted from specific sentence forms. Names are joined literally, ignoring ASCII case. Multiple values may indicate legitimate changes, collaborators or name collisions, not necessarily errors. Check the cited text. Summaries use local term frequency, not generated prose. Sections follow recognized Markdown and English headings, page/spine boundaries, or blocks of up to 20 passages. Book indexing does not retrain neural weights.

### Library learning experiments (phases 73–80)

Use **Train library search** or `.venv/bin/python books.py --session school --embed` after importing. `/semantic topic` shows the top three passages by cosine similarity. This optional 48-dimensional NumPy skip-gram model learns from just this session (up to 12,000 terms, 50,000 sampled adjacent pairs, ten epochs). It has no pretrained vocabulary. Small corpora can give poor rankings. Dashboard training runs in a cancellable subprocess, sharing one analysis-job slot with document indexing and model comparison. It holds a database write transaction while building vectors so concurrent library changes cannot produce stale results; other database writes may wait or fail with a busy error. Use CLI for large libraries. Changing session books invalidates those vectors. The search scans stored passage vectors, not all book text.

`/trace Mira > -builder > location` follows links with evidence. Use `-` to go backwards. Up to six steps, eight values per lookup, twelve retained paths; use the relation names `author`, `builder`, `designer`, `founder`, `inventor`, `creator`, `resource`, `location` or a role plus ` year`. `/steps 2` lists the first 30 explicitly marked procedure lines from book 2. The graph attempts to resolve He/She to the previous actor and It to the previous object in the same passage (at most two continuations). This heuristic can misattribute references. No general narrative reasoning is implied.

Optional English OCR for CLI imports and guided training preparation (not Teach Grove library web uploads): install `tesserocr`, `pillow`, `pypdfium2` in the virtual environment and Tesseract English data on the system. Platform-specific builds may require Tesseract and Leptonica development libraries. Point `TESSDATA_PREFIX` at the directory containing `eng.traineddata` (e.g. from https://github.com/tesseract-ocr/tessdata_fast). Run:

```sh
TESSDATA_PREFIX=/usr/share/tesseract-ocr/5/tessdata .venv/bin/python books.py --session school --ocr scan.pdf diagram.png
```

Uses native text when present and renders only PDF pages with no text. Mixed pages may miss embedded image text. For a previously imported file, remove its old entry before reimporting with OCR. Review OCR evidence before training.

`books.py --export` now also generates cross-book actor → project → location examples with both sources. Ambiguous names and multiple matching answers may create contradictory pairs. To periodically consolidate into separate neural snapshots, run the following manually or from a scheduler with the repository as working directory:

```sh
OPENBLAS_NUM_THREADS=1 .venv/bin/python consolidate.py --session school --limit 1000 --steps 1200
```

Each job hashes the generated stream, samples at most `--limit` records and trains a small new Transformer from scratch only for unseen data/settings. This is bounded replay, not an incremental update of active weights. The output under `grove-data/consolidated` includes plaintext samples, weights and in-sample recall. The cache key is based on session, examples, steps and replay size, not software version; use a fresh `--root` for a new experiment. Session clearing does not erase these exports. No background schedule is installed.

`OPENBLAS_NUM_THREADS=1 .venv/bin/python reading_lab.py` runs a **v0.5 reading experiment**, not a model-family release. It requires the compiled runtime. See `reading_results.json`: a six-sentence synthetic corpus, 24 generated pairs, 12 unseen question strings testing familiar facts. The library uses hand-written patterns; the test is not blind or representative. Neural training recall 24/24; native model-only new wording 4/12; library first answer 12/12. The temporary experiment model is discarded. Do not compare these scores with general assistant accuracy.

### v0.5 · passage training and word selection

[Model card, exact results and reproduction](releases/v0.5/README.md). Select Pocket or Reader in the dashboard for experimental short passage generation. In any mode ask `/span A is red. B is blue. | Color of B?` for a separate **single-word** neural selector and evidence sentence. This is not a general answer verifier; it always selects a word. `/book` remains preferable for document citations.

`OPENBLAS_NUM_THREADS=1 .venv/bin/python consolidate.py --session school --passages` samples direct questions, rule-based paraphrases and evidence-prefixed questions from the retained library to train a separate snapshot. The same bounded replay cap applies. Inspect `examples.jsonl` for extraction mistakes. Long items can be windowed beyond the small network's context. This optional book workflow is separate from the controlled practice-error replay in `release05.py`; no background training or live model replacement is enabled.

### Grove Extract v0.6 · multi-word reading

See [training, license, scores and limitations](releases/v0.6/README.md). This local specialist is called explicitly, not selected as a chat model. Open **Read & learn**, paste a passage, type a question and click **Extract answer**, or try:

```text
/extract The workshop moved to New York City in 2018. | Where did the workshop move?
/findanswer Who conducted the experiment?
/findanswer 1 Who conducted the experiment?
/quiz 1
/quiz 1 6
```

`/extract` answers from the supplied passage only; it does not add it to the library. `/findanswer` [ranks matching book passages](releases/v0.73/README.md), optionally restricted by book ID. With MobileBERT installed it compares up to two answer spans. Otherwise it uses the compact v0.19 reader on the highest-ranked passage. Both return a prediction and nearby text, not verified facts. For single-word structured examples `/span` is still available. `/quiz` lists five study cards and citations starting at an optional question number. Generate source-supported candidate questions from all supported sentences across the entire volume with `.venv/bin/python book_quiz.py 1 cards.jsonl --session school`. Review the cards before training. This exporter uses templates and original text, never treats neural guesses as training labels. Use `OPENBLAS_NUM_THREADS=1 .venv/bin/python profile06.py` on the target board for timing.

## Grove v0.7 · mathematics and science

Re-run `sh install.sh` and restart Grove. Open **Mathematics & science** under chat or use the following in any assistant session. See the [release report and benchmark limitations](releases/v0.7/README.md). `/math help` lists notation. `/science` lists formulas; `/science force` shows parameter order and default units. These commands run local tools, not generated code.

```text
/math 3/4 + 1/6
/math 15% of 80
/math solve x^2-5x+6=0
/math verify (x+1)^2=x^2+2*x+1
/math derivative sin(x)*x^2
/math integrate x^2,0,3
/math limit sin(x)/x,0
/math root cos(x)-x,1
/math system 2,1;1,-1|5,1
/math binomial 5,2,1/2
/convert 72 km/h to m/s
/science force 200 g,5 m/s^2
/science parallel 10 ohm,15 ohm
/science heat 0.5 kg,4184 J/kg/K,20 K
/science gas 1 mol,25 degC,1 L
/science balance Fe + O2 -> Fe2O3
/science mass Ca(OH)2
/science bio heart
/science orbit 5.972e24 kg,7000 km
/science dimensions N
/word A shop has 8 boxes with 6 pens each. How many pens are there?
```

Math uses real variable `x`, exact decimal/rational input, `pi`, `e`, `inf`, `^` for powers, radians by default and `sind/cosd/tand` for degrees. Use explicit `*` for multiplication. Matrix columns use commas, rows use semicolons and `|` separates operands. `stats`, `variance` and `stdev` describe populations. `root` is local to a starting guess. Symbolic results can be unevaluated; simplification may cancel domain restrictions. Use `/calc` for the earlier floating-point calculator.

Solution chemistry examples: `/science molarity 0.5 mol, 2 L`, `/science solute 0.2 mol/L, 500 mL`, `/science solution_volume 0.1 mol, 0.2 mol/L`, and `/science dilution 1 mol/L, 0.1 mol/L, 250 mL`. Dilution returns the stock volume to measure, then dilute **to** the requested final volume; it assumes conserved solute and compatible solutions. Concentrations are amount per final solution volume, not solvent volume. These are textbook calculations, not laboratory procedures or safety advice; check units, assumptions, and results independently. The unloaded divider assumes ideal resistors; the ideal-gas calculation assumes ideal behavior.

You can also ask selected science calculations in ordinary language, for example: “What is the wave speed if frequency is 2 kHz and wavelength is 50 cm?” or “Find stock volume with stock concentration = 1 mol/L, target concentration = 0.1 mol/L and final volume = 250 mL.” Grove shows its interpreted calculation before the answer. The offline recognizer covers specific wordings for force, density, voltage, electrical power, ideal gas pressure, solution chemistry, waves and photon energy; label each quantity and include units. It cannot understand every phrasing or infer missing values, and unrecognized questions follow the normal chat/model fallback. Check the interpretation and the result. Existing slash commands and the dashboard form remain available.

For waves, try `/science wave_speed 2 kHz, 50 cm`, `/science wave_frequency 343 m/s, 0.78 m`, `/science wave_length 343 m/s, 440 Hz`, or `/science photon_energy 5e14 Hz`. Wave speed means phase speed, and speed and wavelength must describe the same medium; frequency uses Hz (or SI-prefixed Hz) as cycles per second, not angular frequency. Photon energy is per photon using the exact SI Planck constant. These equations do not determine the appropriate medium or model for you.

Science inputs are comma-separated; bare values use the listed units, explicit compatible units are converted. Use `K` for temperature changes and `degC`/`degF` for absolute Celsius/Fahrenheit. Cardiac rate defaults to beats per minute. `/science bio` lists reference topics. Some ordinary questions such as “What is 15% of 80?” or “Convert 2 hours to seconds” are recognized directly. `/word` is a separate experimental guess, not a reliable substitute for choosing an equation. Check the displayed operation.

## Grove v0.8 · offline knowledge packs

`sh install.sh` builds the local reference index on first install, separate from chat and books. **50 bundled packs**, about 20 MB to distribute and roughly 273 MiB indexed here. Allow extra free space for SQLite transactions. The packs are curated subsets and references, not complete mirrors. See [source coverage and licenses](packs/README.md) and [measured results](releases/v0.8/README.md). No network, extra Python packages or large language model are required for pack lookup. For a smaller Pi install, use `GROVE_PACKS=none sh install.sh` then select packs. If upgrading an existing index run `packs08.py install` explicitly to refresh all, including previously removed packs.

```sh
.venv/bin/python packs08.py install pi gpiozero formulas elements
.venv/bin/python packs08.py list
.venv/bin/python packs08.py ask '@pi BCM2712'
.venv/bin/python packs08.py remove gpiozero
.venv/bin/python packs08.py install     # all, skips unchanged packs
```

Open **Offline knowledge · v0.8** in the dashboard to inspect licenses, versions, record counts, install/update/remove bundled packs, or search. Changes are synchronous; large indexes may take minutes on a Pi. The preview uses `preview-packs.db`, not `packs.db`. To provision a fresh preview run `.venv/bin/python packs08.py --db preview-packs.db install`. Packs are **shared across sessions**, not private per-user memory. Removing a pack changes future searches, not prior chats, exports, trained weights, or files. SQLite can reuse freed pages without shrinking the file.

Try these in chat (some require installing the corresponding packs):

```text
/packs
/know @wiki greenhouse effect
/know @pi Raspberry Pi 5 processor
/know iron | symbol
/know @wordnet automobile
/comparefacts heart | definition
/chain Japan > capital > definition
/related who wrote the play Hamlet
/ground climate change
/choose Which is a planet? | Earth | Granite | Tree
```

`/know` combines exact labels, optional `subject | relation`, one-hop synonym expansion and keyword ranking. `@slug` restricts the returned sources. Exact natural requests such as “What is the symbol of iron?” also work as a fallback. `/ground` mixes pack evidence with books and indexed notes. `/chain` follows up to six named relations by exact normalized entity labels. Ambiguous labels can join unrelated entities. `/comparefacts` reports differing strings, not an automatic determination of truth. `/related` shows similar **training questions**, not necessarily answers to your question. `/choose` uses the experimental NumPy ranker; see scores before relying on it.

### Adding local data and training

JSON arrays, JSONL objects, CSV with headers, or XML `<facts><fact><subject>…</subject><relation>…</relation><value>…</value></fact></facts>`; optional `ref` for per-record citations. UTF-8; `.gz` accepted. Use JSONL or CSV for large imports. The schema is the same for all four; upstream-native formats need conversion. The following example uses your own CC0 data:

```sh
printf '%s\n' '{"subject":"Orchid","relation":"site","value":"Bergen","ref":"inventory 4"}' > /tmp/local.jsonl
.venv/bin/python packs08.py import inventory --file /tmp/local.jsonl --title Inventory --version 1 --source workshop --license CC0
.venv/bin/python packs08.py ask 'Orchid | site'
.venv/bin/python packs08.py export inventory elements > /tmp/knowledge.jsonl
OPENBLAS_NUM_THREADS=1 .venv/bin/python packs08.py train elements --limit 24 --steps 1600 --file grove-data/facts-run
```

Reimport the same custom slug with updated metadata to atomically replace that pack. Check licenses before sharing derived data. Export includes citations. Training uses the first eligible short pairs in pack order, writes source metadata and a **new** directory with NPZ, native model and training recall. For fine-tuning, pass `--base` with a compatible Grove byte-chat NPZ. No implicit changes to deployed models. For retrieval, use the database rather than expecting neural memorization of an entire reference library.

## Grove v0.9 · accuracy experiments

See [measured results, source credits, limits and training instructions](releases/v0.9/README.md). The included INT8 semantic vectors improve `/choose`, `/extract`, `/findanswer` and `/related` without requiring PyTorch at runtime. `/program` is a separate low-accuracy arithmetic experiment, not a replacement for `/math`. These are specialist models, not an upgraded general chat model.

Optional local Qwen3-0.6B Q4_K_M chat and constrained `/choose` backend (about 397 MB download, allow additional space for installation):

```sh
.venv/bin/python -m pip install 'llama-cpp-python==0.3.16'
.venv/bin/python fetch09.py
```

Restart the dashboard and select **Qwen3 0.6B · Q4**. The download is explicit and checksum verified; inference is offline. Use **Local tools** for the Grove semantic ranker. The Qwen model can still give false answers. No Raspberry Pi inference speed is claimed.

## Grove v0.10 · task accuracy

`/program` and `/word` now compare candidate calculations using a learned ranker and handle common equal-group, count and percentage questions. `/choose` adds training-corpus word associations in Local tools mode. `/extract` and `/findanswer` use the new contextual reader. Use `/program09`, `/word07`, `/choose09` or `/extract09` for the previous predictors. The algorithms remain experimental, especially arithmetic. See [matched results, regressions and training instructions](releases/v0.10/README.md).

[Optional v0.11 Qwen2.5 backend and paired accuracy benchmarks](releases/v0.11/README.md)

[Assisted word problems and evaluation (v0.12)](releases/v0.12/README.md)

[Passage reading and trained question ranking (v0.13)](releases/v0.13/README.md)

[Optional film evidence for /fact and evaluation](releases/v0.14/README.md)

[Optional Hot 100 performer evidence and paired results](releases/v0.15/README.md)

[Offline Wikipedia passage search and routing experiments](releases/v0.16/README.md)

[Learned passage ranking and paired evaluation](releases/v0.17/README.md)

[Compact joint span reader and full development results](releases/v0.18/README.md)

[Compact reader context correction and paired results](releases/v0.19/README.md)

[Optional MobileBERT reader: installation and paired benchmarks](releases/v0.20/README.md)

[Army manuals: experimental Grove model and offline excerpt search](releases/v0.21/README.md)

[Accuracy and retention audit, manual exam and release check](releases/v0.22/README.md) · try `/accuracy`

[Exact decimal arithmetic category pass and independent tests](releases/v0.23/README.md)

[Chronological location tracker and bAbI regression evaluation](releases/v0.24/README.md) · try `/track`

[Controlled-English logic benchmark and usage](releases/v0.25/README.md) · try `/logic`

[Physical conversion audit and reproducible external tests](releases/v0.26/README.md)

[Offline intent classifier and CLINC150 benchmark](releases/v0.27/README.md) · try `/intent`

[Optional dense factual retrieval experiment](releases/v0.28/README.md) · `/fact28`

[Offline Wikipedia biographies and birth-year audit](releases/v0.29/README.md) · `/bio`

[Offline biography keyword search and alternate names](releases/v0.30/README.md) · `/biosearch`

[Two-source biography lookup and conflict reporting](releases/v0.31/README.md)

[Country and territory lookup, source license and capital evaluation](releases/v0.32/README.md) · `/geo`

[Multi-passage question answering and evaluation](releases/v0.33/README.md) · `/manualqa` and `/wikiqa`

[Intent recognition with swapped-letter recovery](releases/v0.34/README.md)

[Experimental worked-example arithmetic and resumable benchmark](releases/v0.35/README.md) · `/word35`

[Experimental arithmetic retry](releases/v0.36/README.md) · `/word36`

[Exact arithmetic program evaluation](releases/v0.37/README.md) · `/word37`

[Experimental retrieval of worked arithmetic examples](releases/v0.38/README.md) · `/word38`

[Learned arithmetic example selection](releases/v0.39/README.md) · `/word39`

[Positional program transfer: rejected experiments and coverage analysis](releases/v0.40/README.md)

[Local equation verification, MiniLM retrieval and Kiwix archives](releases/v0.41/README.md) · `/equation`, `/semantic41`, `/zim`

[Hybrid manual retrieval](releases/v0.42/README.md) · `/manual42`

[Evidence-weighted answer selection](releases/v0.43/README.md) · `/manualqa43`

[Frozen 40-question manual transfer evaluation](releases/v0.44/README.md) · `/accuracy`

[Phrase-assisted manual QA and retest](releases/v0.45/README.md) · `/manualqa45`

[Experimental WebQuestions retrieval](releases/v0.46/README.md) · `/fact46`

[Expanded offline encyclopedia search](releases/v0.47/README.md) · `/library47`

[Passage-assisted factual retrieval](releases/v0.48/README.md) · `/fact48`

[Relationship reranking experiments and negative results](releases/v0.49/README.md)

[Multi-document selection and reading](releases/v0.50/README.md) · `/bridge`

[Directed two-document reading](releases/v0.51/README.md) · `/bridge51`

[Comparing dates and quantities across documents](releases/v0.52/README.md) · `/bridge52`

[Command-free specialist selection and examples](releases/v0.53/README.md)

[Linked geography questions and session follow-ups](releases/v0.54/README.md)

[Biography follow-ups and age calculations](releases/v0.55/README.md)

[Working memory and topic switching](releases/v0.56/README.md)

[Semantic session search](releases/v0.57/README.md) · `/recall solar battery location`

[Conversational recall](releases/v0.58/README.md) · “What did we discuss about solar batteries?”

[Battery-bank calculations from conversation history](releases/v0.59/README.md)

[Default passage reading](releases/v0.60/README.md) · `/extract` prefers installed MobileBERT in Local tools.

[Two-document date comparison](releases/v0.61/README.md) · recovery of joined calendar dates.

[Yes/no comparisons across documents](releases/v0.62/README.md) · optional local Qwen.

[Semantic factual ranking](releases/v0.63/README.md) · `/fact63` with local MiniLM.

[Full-bank MiniLM retrieval](releases/v0.64/README.md) · experimental `/fact64`.

[Learned factual answer selector](releases/v0.65/README.md) · experimental `/fact65`.

[Shared movement and pronoun tracking](releases/v0.66/README.md) · `Jo and Lee went to the lab. Then they walked to the park. Where is Lee?`

[Short arithmetic stories](releases/v0.68/README.md) · `/school Each notebook costs 5 dollars. How much will 7 notebooks cost?`

[Experimental multi-step answer ranking](releases/v0.69/README.md) · `/steps69` compares arithmetic programs.

[Experimental arithmetic with quantity roles](releases/v0.71/README.md) · `/school71` for short stories.

[Manual QA update and evaluated limitations](releases/v0.78/README.md) · `/manualqa` now uses phrase-aware reading with source-bound answer completion.

[Open-book multiple choice](releases/v0.79/README.md) · Import a book, then try `/bookchoice Which planet is called the Red Planet? | Venus | Mars | Saturn`.

[Library reading with and without choices](releases/v0.84/README.md) · `/readbooks [book number] question` compares passages using MobileBERT. `/bookchoice` now rejoins split paragraphs; `/bookchoice79` keeps the original method.

[Ordinary chat accuracy and reference data](releases/v0.87/README.md) · Ask “Who wrote Pride and Prejudice?”, “How many feet are in a mile?” or “What is the atomic number of oxygen?” directly.

### Optional Ollama chat (v0.88)

Run Ollama on the same host as Grove. Use `ollama list` to choose an installed local model. Add an entry such as `"Local Qwen": "ollama:qwen3:8b"` inside `models` in `settings.json`, substituting the actual tag. Restart `python dashboard.py` (not `--preview`) and select Local Qwen. Alternatively use `python assistant.py --model 'Local Qwen'`. No weights are bundled; the dashboard can request a model download after your approval.

Grove's existing specialists still answer first. For generation, the server sends the profile, recent conversation, question and any `/ground` excerpts to the local Ollama `/api/chat` endpoint on port 11434. Use a local rather than cloud-backed tag for offline use. Temperature is zero; optional top-level `ollama_context` defaults to 8192 tokens. Actual capacity and memory consumption depend on the model and hardware. The adapter does not enable image inputs or agent tools. Inspired by the [Ollama deployment example](https://github.com/Wassimyounes01/qwen38-uncensored/tree/fffca789e393a2d9c93d37e14c97cfc55a074eb1); no upstream prompt, scripts or model changes are required.

[Real Qwen comparisons and mirrored choice scoring](releases/v0.89/README.md) · Select Qwen2.5 Coder 1.5B · Q4 and use `/stablechoice question | option A | option B`.

[Offline hybrid library retrieval](releases/v0.93/README.md) · Import books, run `/indexbooks` once, then ask `/readbooks` questions or use the Local tools fallback.

[Learned answer selection](releases/v0.94/README.md) · Indexed `/readbooks` compares up to 24 candidate spans. `/readbooks93` retains the previous decoder.

[Answer-first multiple choice](releases/v0.96/README.md) · `/bookchoice` now checks a question-only extraction against the options in indexed libraries. `/bookchoice83` keeps the faster previous method.

[Optional local reference search](releases/v0.98/README.md) · `/sources Who painted the Mona Lisa?` displays up to three related excerpts from indexed reference works.

[Comparative geography and science](releases/v0.99/README.md) · Ask “Which planet is hotter, Mercury or Venus?” or “What is the capital of the largest country in South America?” in ordinary chat.

### CSV questions (v0.99 tables)
Import UTF-8 CSV under Books, select its number and use Ask table, or type
`/table 1 sum Profit where Region = West`, `/table 1 Which city had the highest profit?`
or `/table 1 What was the profit in Boston?`. Check the operation and data row numbers.
**Estimated interpretation** is experimental; prefer explicit calculations.
See [evaluation and limits](releases/v0.99-tables/README.md).

Ordinary chat also answers [biographical date questions](releases/v0.99-bio/README.md), e.g. “When was Alan Turing born?”

### Ordinary chat: historical records and dates

Try “When did Marie Curie win the Nobel Prize?”, “Who was US president in 1865?”,
“Who won the 2019 FIFA Women's World Cup?”, “What day of the week was July 4, 1776?”
or “Convert 101010 from binary to hexadecimal”. These bundled lookups and calculators
work without a model download. See [measurements, sources and limits](releases/v0.99-open/README.md).
World Cup results derived from [The Fjelstul World Cup Database](https://www.github.com/jfjelstul/worldcup),
© 2023 Joshua C. Fjelstul, Ph.D., [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/legalcode).

### Experimental Reference QA

Select **Qwen2.5 Coder 1.5B · Q4** and the **Reference QA** profile. Ask a short
factual question ending in `?`. When Grove uses a local reference, it shows the
passage below the generated answer. A consulted passage is not proof. See
[setup, results and limitations](releases/v0.99-context/README.md).

See the [independent inference and precision audit](releases/v0.99-runtime/README.md) for Qwen3 runtime, position sensitivity and BF16 comparisons.

### Expanded references and learned evidence checks

Reference QA now displays a local question–answer span score for answers found
in the consulted excerpt. If absent it can show a separately labeled passage found
**after** generation. Neither is proof. Build the optional 630,000-record DBpedia
index with `python expand99.py /path/to/dbpedia_csv.tar.gz`. See [downloads,
training, benchmark results and limits](releases/v0.99-foundation/README.md).

### Evidence reader — answers from your own text

Select **Local tools → Evidence reader**. Paste a passage in **Read & learn** and
choose **Read with Evidence reader**, or upload text in **Book library**, click
**Index paragraphs · MiniLM**, and ask a question in chat. Index again after
adding books. Extracts include the source and a verbatim quote. The optional
match label describes evidence strength, not verified truth. See [installation,
training and measured accuracy](releases/v0.99-adapt/README.md).

[Qwen3 Reference QA and experimental adapter](releases/v0.99-lora/README.md)

[Long pasted documents](releases/v0.99-long/README.md): Read & learn → Read with Evidence reader. Separate paragraphs with blank lines. Answers include a section number and quotation when long-document reranking is active.

[Offline cities, airports and time conversion](releases/v0.99-travel/README.md): try “How many miles from JFK to LAX?” or “What is the nearest airport to Mills, Wyoming?” in Default chat.

[Historical US congressional records](releases/v0.99-civic/README.md): ask “Who represented Wyoming in the Senate on January 15, 2007?” or “What state did the US president in 2012 represent in the Senate?”

[Offline knowledge graph](releases/v0.99-graph/README.md): `/graph relations` lists available links. Try `/graph NVDA > ^ticker > headquarters` or ask about the capital of a Nobel winner’s birth country. Also supports session books and imported fact packs.

[Semantic planner](releases/v0.99-plan/README.md): Default chat can now infer paths through the knowledge graph. Try `/plan Which stock exchange lists Microsoft?` or `/plan books` followed by a question about linked facts in session books.

[Optional disk atlas and training audit](releases/v0.99-scale/README.md): build offline with `python scale99.py`, then try `/graph atlas Tokyo, Japan > country > currency code` or `/graph atlas stats`. Population and biography records are historical snapshots.

[Optional supplementary Wikipedia paragraphs](releases/v0.99-prose/README.md) for `/sources`, with revision links and local build instructions.

[Optional semantic answer transfer](releases/v0.99-transfer/README.md) for Local tools → Default with an indexed Natural Questions pack.
[Review of external AI/data repositories](releases/v0.99-resources/README.md): relevance, licensing cautions, and suggested evaluation paths.
[Offline AIMA Zebra solver](releases/v0.99-aima/README.md): `/zebra` solves the five-house constraint puzzle.
[Accuracy-focused repository audit](releases/v0.99-accuracy/README.md): repo priorities and a reproducible PopQA coverage diagnostic.

### Startup follow-up

Studio control setup and saved-job polling are deferred from the initial chat
startup path. Optional Writing/Coding dialog DOM is created on demand. Earlier
chat messages can be loaded explicitly in bounded pages without deleting saved
history. Frontend assets use private content-versioned caching; restart Grove
after frontend updates and reload the page to pick up a new shell.

These changes reduce eager work and repeat transfers. Device profiling was
intentionally not performed, so no Pi-specific load-time reduction is claimed.
See `web/README.md` for delivery behavior and CI regression limits.

### Explicit logic checking

Grove can check small sets of propositional assumptions locally, without a
model, network access or code execution:

```text
/reason fact: rain; fact: cold; if rain and cold then snow; if snow then delay; query: delay
```

It reports supported, negated, conflicting, or unknown conclusions, with a short
rule derivation. Use `not rain` for explicit negation. Missing facts are **not**
false, rules do not run backwards, and conflicting facts do not imply unrelated
claims. These are deductions from supplied assumptions, not verified facts about
the world. Labels are plain names, not natural-language predicates, arithmetic,
quantifiers or executable expressions. Use `/reason help` for syntax. Limits:
8000 characters, 80 statements, eight premises per rule, one query.

Generated model answers now also receive compact guidance to check constraints,
units and calculations, distinguish evidence from assumptions, ask for essential
missing information and give brief justifications when useful. This is guidance,
not a guarantee of correctness or an additional verification model. Existing
short-answer profiles remain in effect. No extra model generation pass, model
download, automatic internet access or startup import of the logic checker is
required. Explicit logic turns use normal local workspace history.

The logic checker also supports alternative conditions:

```text
/reason fact: snow; if rain or snow then delay; query: delay
```

Use either `and` or `or` in a rule, not both; write separate rules for mixed
logic so grouping is explicit. Each rule allows up to eight conditions or
alternatives. An unknown result lists unmet conditions from up to eight direct
candidate rules, where available. These are missing premises, not suggested
facts to accept as true, and not a complete/minimal explanation of all possible
proofs. Derivations warn when they use a label whose negation also follows.

Reasoning tests include an independent exhaustive truth-table oracle for small
positive propositional theories (240 generated queries), plus negative,
contradictory, cyclic, alternative-condition and malformed-input cases. This
validates the bounded checker, not the general reasoning quality of a language
model. Model guidance now also calls for checking multi-part constraints and
considering alternatives; no extra inference passes or remote services are used.

## Reliability workflows (`/coach`)

Type `/coach help` in chat or the terminal. These tools are explicitly invoked;
Grove does not infer permission to mutate data, execute a plan, or train a model.

### Tools, clarification and evidence

Narrow arithmetic requests such as `calculate (18+6)*3` use the existing safe
calculator. `convert 125 cm to m` and `convert 2 hours to minutes` use
dimension-checked decimal conversion; `what is 15 percent of 200?` and
`what percent of 32 is 8?` use checked percentage calculations. A missing source
unit prompts a clarification instead of a guess; incompatible units are rejected.
Other unit names retain the existing specialist routing.
Arithmetic retains the calculator's floating-point limits; decimal conversions
use Python's default 28-digit context and are not exact for repeating results.
This is not a general natural-language tool-calling agent.

`/coach evidence car service` searches configured document indexes with a small,
transparent synonym/plural expansion and returns up to five quoted excerpts
labeled `[S1]`, etc. It uses up to 16 meaningful query terms, looks for
multi-term matches (including bounded synonyms) before broad fallback and
ranks by query-term coverage, phrase, direct wording and filename. It identifies
which terms the top excerpt matched and which are missing; no matches yields no
answer rather than a guess. `/ground` uses the same index ranking and suppresses
partial excerpts when a full match is available. Simple `subject is number unit`,
`subject: number unit` and `subject is equal to number unit` disagreements are
flagged as possible disagreements with their source labels;
this heuristic cannot detect all conflicts and context can explain differences.
Equivalent numeric spellings such as `5` and `5.0` are not flagged as conflicts.
Sources are not instructions. Excerpt labels identify retrieved text, not proof
of every claim. No page numbers or sources are invented. These are the configured
shared document indexes, not a search across other workspaces' conversation data.

### Optional review

```text
/coach verify {"question":"calculate 2+2","answer":"5","requirements":["4"]}
```

The default review checks literal requirement text and compares supported tool
answers exactly; it does not prove semantic or factual correctness. Add
`"model_check":true` to request **one extra inference pass** with the selected,
configured Ollama/GGUF chat model. Local tools alone cannot perform that pass.
The same model may repeat the same errors. This review receives only the
explicit question, candidate and requirements, not conversation history. It
uses the configured model endpoint, whose privacy/network characteristics still
apply. There is no automatic revision, action execution or hidden retry loop.

### Manual, resumable plans

```text
/coach plan new {"id":"build","approved":true,"steps":[{"text":"Review parts"},{"text":"Assemble","depends":[1]}]}
/coach plan approve build 1
/coach plan done build 1
/coach plan show build
```

Plans contain 1–20 steps with dependencies on earlier steps. Each step needs
explicit approval before completion; prerequisites must already be complete.
`plan block build 2` marks a blocker and resets that step's approval. Reapproving
a blocked step permits manual progress. Repeated completion is idempotent.
These are persistent checklists—not autonomous task execution—and do not check
whether real-world work actually happened.

### Inspectable, expiring preferences

```text
/coach memory set {"id":"units","text":"Prefer metric units","days":30,"approved":true}
/coach memory list
/coach memory delete units
```

Only explicitly approved text is remembered by this feature. It is labeled as a
user-provided preference, not verified world knowledge. Expiry is 1–365 days;
expired entries remain inspectable but are excluded from model context. At most
eight active preferences/1000 characters enter model context. No inferences are
silently promoted to memories. Editing uses the same `memory set` command.

### User-approved correction cases

```text
/coach cases add {"id":"addition","question":"calculate 2+2","expected":"4","approved":true}
/coach cases run
/coach cases export
/coach cases delete addition
```

Runs compare exact expected outputs using only safe deterministic routes and
`/reason`. Other questions are explicitly `unsupported`, not silently counted
as passing or sent to a model. The JSON export can be used for a separately
reviewed evaluation. Cases never automatically replace saved answers, become
verified facts, or train weights. Use `/teach` separately for existing explicit
saved-answer behavior.

Coach memory, plans and cases live as namespaced workspace notes and participate
in existing inspection, backup, restore and workspace clear. There are at most
100 coach records per workspace. They are plaintext local data. Commands/results
also appear in normal conversation history: deleting a coach record does not
remove copies from past turns, backups, or exports. Use existing history/workspace
controls for those copies. Do not store secrets in a shared preview.

### Evaluation and model advice

Run `python reasoning_eval.py` (optionally `--output report.json`) for a small,
repeatable offline evaluation covering tools, ambiguity, multi-step logic,
conflicting/missing evidence and quoted document retrieval. It also runs in CI;
unit tests cover workflow approval, expiry, isolation and optional review bounds.
This is a functional regression suite, **not a general intelligence benchmark**.

`/coach models` offers conservative starting advice from effective available
memory: built-in tools below 1200 MiB, compact chat from 1200 MiB, standard
from 3000 MiB, capable (3B) from 5000 MiB, advanced (7B) from 8000 MiB, and
large (14B) from 16000 MiB. These thresholds are **heuristics**, not
measured device capacity or quality guarantees. It neither changes settings nor
downloads models. Validate actual latency, memory and answer quality before
choosing a larger model. No Pi model benchmark was possible in this environment.

## Measurement-aware STEM tools

Alongside the existing STEM calculators, Grove now supports measurement
uncertainty, unit-compatible sample statistics, and dimensional comparisons:

```text
/science uncertainty add 10 +/- 0.2 cm, 20 +/- 1 mm
/science uncertainty subtract 10 +/- 0.2 cm, 20 +/- 1 mm
/science uncertainty multiply 2 +/- 0.1 m, 3 +/- 0.2 m
/science uncertainty divide 10 +/- 0.2 m, 2 +/- 0.1 s
/science sample 1 m, 110 cm, 0.9 m
/science checkunit N -> kg*m/s^2
```

`±` can replace `+/-`; scientific notation is supported. Each uncertainty is an
**absolute standard uncertainty in the same unit as its value**, not a percent.
The tools assume independent inputs and use first-order propagation, showing
the applied formula. Multiplication handles zero-valued measurements without
relative-error division. Division rejects zero denominators and warns when the
denominator is within five standard uncertainties of zero. That warning is a
heuristic, not a confidence bound; nonlinear propagation can fail elsewhere too.

Sample statistics require 2–200 compatible, individually unit-labeled values.
Grove converts them to the first value's unit and reports mean, sample standard
deviation (`n-1`) and standard error (`s/sqrt(n)`). Standard error assumes
independent observations. No confidence interval, distribution, systematic error
or covariance is inferred from these inputs.

Propagation output uses base SI units and ten significant display digits; those
digits are **not a claim of experimental precision** or automatic significant-
figure rounding. Offset temperature units such as Celsius/Fahrenheit are
rejected for these measurement tools: use kelvin and kelvin uncertainties.
Existing ordinary temperature conversion remains available separately.

`checkunit` compares dimensions only. Matching dimensions cannot establish
correct numerical factors, physical assumptions, or a valid scientific model.
Inputs are bounded, use the existing restricted unit parser, and never execute
arbitrary expressions. Tools use the existing Pint dependency, load on demand,
and require neither a language model nor internet access.

### Unit-aware lab data analysis

```text
/science fit 0 s:1 m, 1000 ms:3 m, 2 s:5 m
/science weighted 10 +/- 1 cm, 120 +/- 20 mm
```

`fit` accepts 3–200 `x:y` pairs, with units on every coordinate. Compatible units
are converted to the first pair's x/y units. Ordinary least squares reports
slope, intercept, residual RMSE (divisor n), R-squared and the first 12 residuals
in input order. It fits an intercept, uses equal weights, and assumes x error is
negligible. Constant x is rejected; constant y produces an undefined R-squared,
not a misleading perfect-fit score. A high R-squared does not establish
causation, validate a scientific model or quantify prediction uncertainty.
No regression confidence intervals or uncertainty in x are handled.

`weighted` accepts 2–200 measurements of the **same constant**, each with a
strictly positive absolute standard uncertainty. It computes the inverse-
variance weighted mean and combined standard uncertainty, plus reduced
chi-square (n-1). Zero uncertainties are rejected rather than assigned infinite
weight. Measurements must be independent and uncertainties appropriately
calibrated; shared systematic errors invalidate the simple formula. Large
reduced chi-square can signal disagreement or underestimated errors, but is not
an automatic rejection rule. Grove does not rescale uncertainties or infer a
confidence interval.

Both tools reject incompatible/offset units, retain the existing input bounds,
and run locally without a model. Results use finite floating-point arithmetic
and ten significant display digits—not guaranteed measurement precision. Very
extreme scales may need rescaling; small weights can become numerically
negligible. Existing measurement examples and assumptions above still apply.

### Low-voltage electronics helpers

```text
/science electronics help
/science electronics led 5 V, 2 V, 10 mA
/science electronics resistor 5 V, 330 ohm, 0.25 W, 5 %
/science electronics rcfilter 10 kohm, 100 nF
/science electronics rccharge 10 kohm, 100 uF, 5 V, 1 s
/science electronics rcdischarge 10 kohm, 100 uF, 5 V, 1 s
```

- **LED:** supply, forward voltage, target current. Computes ideal resistance,
  rounds upward to an E12 nominal value, then recomputes nominal current and
  resistor dissipation. A 2x power-rating target is a starting heuristic, not a
  thermal guarantee. E12 spacing does not specify tolerance. LED forward voltage
  is assumed fixed; worst-case supply, LED drop and resistor tolerance still
  need checking. No LED/GPIO rating is assumed from the requested current.
- **Resistor:** fixed applied DC voltage, resistance, rated power, resistance
  tolerance. Calculates dissipation/current at minimum resistance and flags
  power-rating exceedance. Passing this check does not account for temperature
  derating, pulse/working-voltage limits, mounting, supply tolerance or faults.
- **RC:** filter mode returns time constant and ideal first-order cutoff.
  Transient modes additionally take supply/initial voltage and elapsed time;
  charge starts at zero, discharge starts at the specified initial voltage.
  Outputs include capacitor voltage, current magnitude and stored energy.
  Components/source are ideal with negligible loading. These results do not
  check capacitor voltage rating/polarity, ESR/leakage, initial resistor power,
  touch safety, or whether the circuit has actually discharged.

These helpers reject negative/zero quantities where physically inappropriate,
incompatible units, invalid tolerances and nonfinite results. Explicit voltages
are capped at 60 V to keep the helpers scoped away from mains/high-voltage
work; **that cap is not a safety threshold**. Low-voltage supplies and capacitors
can still cause fire, burns and component damage. Raspberry Pi GPIO is not 5 V
tolerant; use suitable drivers/protection for motors and relays rather than
connecting them directly. No live circuit measurement or hardware validation
is performed, and no arbitrary circuit simulation is implied.

### Digital interfaces, regulator losses and reactance

```text
/science electronics logic 0.4 V, 2.9 V, 0.8 V, 2 V, 3.3 V, 3.6 V
/science electronics linearreg 12 V, 5 V, 200 mA
/science electronics capacitive 1 kHz, 100 nF
/science electronics inductive 1 kHz, 10 mH
```

`logic` takes six explicitly supplied worst-case voltage limits in this order:
**driver VOLmax, driver VOHmin, receiver VILmax, receiver VIHmin, maximum
actual driver output voltage, receiver absolute maximum input voltage**. It
computes static LOW/HIGH noise margins and separately flags overvoltage. Supply
names such as “3.3 V” and “5 V” alone cannot establish compatibility. A positive
margin does not check timing, receiver recommended operating limits, loading,
transients, negative undershoot, common-ground quality or power-off backfeeding.
Absolute maximum is a damage limit, not an acceptable continuous operating
target. Use the relevant datasheet limits at actual temperature, supply and
load. Unipolar nonnegative signals are assumed; no level shifter is designed.

`linearreg` estimates `(Vin-Vout)*Iload` dissipation and `Vout*Iload` load power.
The reported `Vout/Vin` efficiency ignores quiescent current and is undefined at
zero load; a zero-load estimate does not prove zero real dissipation. It is not
a switching-converter model. Actual dropout, thermal resistance, junction
temperature, stability capacitors, transients and all component ratings remain
unchecked. Input must exceed output, but that alone does not establish adequate
dropout headroom.

`capacitive` and `inductive` report ideal sinusoidal steady-state reactance
magnitudes and impedance signs (`-j` for C, `+j` for L). Frequency must be given
in Hz/cycles per second, not angular frequency or RPM. Real winding resistance,
ESR, core saturation, parasitics and self-resonance are omitted. The helper does
not determine a complete circuit's impedance or verify component ratings.
All existing low-voltage-helper scope and safety limitations still apply.

### Resistor color bands and loaded dividers

```text
/science electronics bands yellow violet red gold
/science electronics bands brown black black red brown
/science electronics loadeddivider 5 V, 10 kohm, 10 kohm, 10 kohm
```

`bands` decodes common four- or five-band resistor markings **in the supplied
reading direction**, including gold/silver multipliers, tolerance and nominal
resistance interval. Colors can be separated by spaces or commas; `grey` and
`gray` are accepted. It does not recognize photographs, decide orientation,
decode special/six-band/single-band parts, or infer power rating, voltage rating
or temperature coefficient. Nonstandard/ambiguous markings require the part's
documentation. Resistance measurements require power removal and safe stored-
energy discharge; other in-circuit paths can change the reading.

`loadeddivider` takes supply voltage, top resistance, bottom resistance and
load resistance **across the bottom resistor**. It reports unloaded and loaded
output, loading reduction, unloaded Thevenin resistance, branch/supply currents,
and dissipation in each resistor/load. For example, three equal 10 kohm
resistances at 5 V produce 1.6667 V loaded, not the unloaded 2.5 V. Kirchhoff
current and power conservation are covered by regression tests.

The model is static DC with an ideal source and resistive load, not an ADC
sampling or dynamic digital-interface model. Supply/component tolerances,
ratings, input clamps/leakage, startup, power-off backfeeding and thermal
conditions remain unchecked. Resistance inputs are bounded to 0.001 ohm–1 Tohm;
the existing 60 V input cap is scope control, not a safety guarantee. A divider
is neither a regulated supply nor a universally suitable logic-level shifter.

### Pull-up sizing estimates and energy-based runtime

```text
/science electronics pullup 3.3 V, 4.7 kohm, 100 pF
/science electronics battery 10 Wh, 2 W, 85 %
```

`pullup` takes rail voltage, resistance and **total** lumped bus capacitance.
It reports sink current/resistor dissipation for an ideal 0 V LOW state, RC time
constant, and rail-relative 10–90% and 30–70% rise times (`ln(9)*RC` and
`ln(7/3)*RC`). They are not receiver threshold crossings. The tool does not infer
maximum clock rate or certify I2C/other bus compliance: check the applicable
standard's timing definition, actual sink/VOL specification, leakage, parallel
pull-ups, power domains and interconnect behavior. Actual GPIO voltage/current
limits and resistor ratings still require checking.

`battery` takes usable **battery-side energy** (Wh or an equivalent energy
unit), constant load power, and conversion efficiency (greater than 0 through
100%). It reports energy delivered, idealized runtime and battery-side power.
For 10 Wh, 2 W and 85%, estimated runtime is 4.25 hours. mAh alone is rejected:
charge is not energy, and nominal voltage alone may not establish usable Wh.
Do not apply efficiency twice to output-side usable-energy measurements.

These estimates do not infer usable energy from a battery label or discharge
curve. Standby losses, peaks, temperature, aging, discharge rate, converter
dropout and protection cutoff can reduce runtime. No charging circuit, pack
construction, cell selection, allowable discharge current or battery-protection
safety is designed or verified. Use validated manufacturer data/measurements;
all earlier electronics scope and safety caveats remain applicable.

### Dashboard electronics controls

Open **Math & science**, then choose **Electronics** in the Topic selector.
The dashboard offers all 13 electronics helpers with labeled fields, editable
unit-bearing examples and operation-specific assumptions. “See examples” opens
the electronics command help. Input labels distinguish all six logic-interface
limits; the display does not reduce those checks to nominal supply voltages.

The catalog is fetched only when the Math & science panel opens; no calculator
or numerical backend is initialized just to load the initial chat page. Until
the catalog arrives, Calculate stays disabled. Restart Grove and reload after
frontend updates so versioned assets and the new catalog stay in sync. The same
backend validation and safety limitations apply to dashboard and text commands.

## Additional educational subjects

In **Math & science → Topic**, choose Mechanical engineering, Chemistry
calculations, Biology tools, or Python debugging (static). Existing chemistry
and life-science references remain available alongside these new tools. Each
new operation has labeled examples and text-command help:

```text
/science mechanical help
/science chemistry help
/science biology help
/science programming help
```

### Mechanical engineering

```text
/science mechanical torque 20 N, 0.25 m
/science mechanical lever 100 N, 0.2 m, 0.5 m
/science mechanical spring 100 N/m, 20 mm
/science mechanical gear 20, 60, 120 rpm, 1 N*m, 90 %
/science mechanical shaft 2 N*m, 300 rpm
```

Computes perpendicular torque magnitude; ideal static lever effort/mechanical
advantage; linear spring force/energy; single-external-gear-pair speed/torque and
power; and steady shaft power. Gear tooth counts are integers and efficiency
must be above 0 through 100%. Forces and motion are magnitudes; a single external
gear pair reverses direction. These textbook estimates do not model friction
unless represented by the supplied gear efficiency, dynamic loads, fatigue,
geometry beyond the specified arms, or component/material ratings. They do not
certify structures, lifting equipment or machine safety.

### Chemistry calculations

```text
/science chemistry masspercent 5 g, 100 g
/science chemistry yield 8 g, 10 g
```

Mass percentage uses **total solution mass including solute**, not solvent-only
mass or solution volume. Percent yield requires an independently established
theoretical yield; values above 100% flag possible purity/measurement/assumption
issues rather than silently clipping the result. No synthesis protocol,
chemical identity/purity, reaction feasibility or hazard assessment is inferred.
Existing molarity, dilution, formula mass and balance tools are unchanged.

### Biology tools

```text
/science biology dna ACGTNNACGC
/science biology magnification 20 mm, 10 um
```

Generic DNA analysis accepts 1–4000 bases A/C/G/T/N, reports base counts, GC among
known bases, lower/upper GC bounds including unknown N, and the reverse
complement. Input is assumed written 5-prime to 3-prime; N remains unknown.
There is no organism identification, functional/pathogenicity prediction,
experimental protocol, or biological safety assessment. FASTA headers and
other alphabets are rejected explicitly. Magnification compares calibrated
lengths of the same feature; display resizing changes it. Magnification is not
resolution, optical quality or a diagnostic conclusion.

### Programming/debugging

```text
/science programming inspect def add(a, b): return a + b
```

Static Python inspection parses source **without execution**. It reports syntax
locations and a small checklist: bare except, literal mutable defaults, direct
eval/exec calls and literal shell=True arguments. Source is bounded to 6000
characters/2000 syntax nodes; at most 20 findings are shown. Aliases, data flow,
dependencies, runtime behavior and type correctness are not analyzed. “No
findings” is not a test pass or security proof. The dashboard provides a multiline
source field; no shell, program or model-generated action is run. For full
project workflows, the existing reviewed coding editor remains separate.

All new subject tools load on demand, reuse restricted unit parsing where
applicable, reject invalid/nonfinite results, and require no model or internet.
Numerical output remains finite-precision textbook analysis, not hardware,
clinical, laboratory or structural validation.

### Subject follow-up: pulleys, particle counts, microscopy and Python pitfalls

```text
/science mechanical pulley 400 N, 4, 80 %, 0.5 m
/science chemistry particles 2 mol
/science biology scalebar 20 mm, 10 um, 50 mm
```

- **Pulley:** load force, supplied number of supporting strands (1–100), overall
  lifting efficiency, and load travel. Reports effort, ideal rope travel and
  input/output work. It assumes ideal geometry; it does not infer reeving from
  a drawing, calculate anchor forces, include pulley/rope weight or assess
  descent/braking. It cannot establish safe working loads or lifting safety.
- **Particle count:** converts amount in mol/equivalent amount units using exact
  SI Avogadro constant `6.02214076e23 mol^-1`. State what entity is counted;
  atoms/molecules/ions, mass-to-amount conversion and dissociation are not
  inferred. Output still uses limited floating-point/display precision.
- **Scale-bar calibration:** displayed bar length, actual bar length, displayed
  feature length. Reports estimated actual feature length in micrometers. Bar
  and feature must share the same image scale. This does not correct optical
  distortion, perspective or measurement uncertainty, or infer resolution or
  diagnosis. Use length units for both displayed measurements, not raw pixels.
- **Static Python inspection** additionally flags duplicate literal dictionary
  keys, nonempty-tuple assertions that are always truthy, and identity tests
  against non-None/non-boolean value literals. It does not execute source or
  resolve dynamic values/aliases; findings are a limited review checklist, not
  proof of correctness/security. None/boolean singleton checks are not flagged.

The dashboard catalog automatically includes these additions after restart and
reload. Earlier subject-specific scope, assumptions and safety limits remain.

### Nominal stress, mass-to-moles and sequence comparison

```text
/science mechanical stress 1000 N, 100 mm^2
/science chemistry amount 18 g, 18 g/mol
/science biology compare ACGTN, ACGTA
```

**Stress** reports nominal direct axial force/area magnitude, not maximum stress
or allowable load. It excludes bending/torsion, buckling, concentrations,
fatigue, material properties and geometry-specific load distribution. No
structural or lifting safety conclusion follows.

**Amount** converts mass using an explicitly supplied positive molar mass. It
does not identify a substance, account for purity or resolve mixtures/hydrates.
No laboratory procedure or reaction feasibility is inferred.

**DNA comparison** compares pre-aligned, equal-length, same-orientation A/C/G/T/N
sequences position by position. It reports known matches/mismatches, unknown
positions, identity among known positions and full-length identity bounds.
`N` versus `N` is still unknown, not a confirmed match. Each sequence is limited
to 4000 bases and the full subject command remains bounded to 8000 characters.
This is not sequence alignment or variant/organism/function interpretation.

**Python static checks** now additionally compile the bounded syntax tree to an
unexecuted code object to catch context errors that parsing alone permits,
such as top-level return/break/continue, invalid nonlocal and unsupported
top-level await. Neither compilation nor inspection runs imports, statements or
file writes from submitted code. Runtime correctness/security and dependency
availability remain unverified. Regression tests check these context errors and
verify that a submitted file-writing statement creates no file.

### Scientific correctness audit

The first focused correctness audit and confirmed repairs are recorded in
[`docs/SCIENTIFIC_AUDIT.md`](docs/SCIENTIFIC_AUDIT.md). It covers SI symbol case,
nonzero-input underflow, temperature differences, selected uncertainty and fit
edge cases, and reactance intermediates. The audit is deliberately scoped—not
an exhaustive scientific validation or approval for safety-critical use.

### Correcting STEM inputs

Failed science/conversion calculations now label incompatible dimensions,
unknown units, invalid input requirements, undefined division, numerical range
problems and unavailable calculations separately. Unit feedback calls out
case-sensitive symbols. A failed result is still ordinary chat text, not a
successful numerical answer or an automatic retry instruction.

In the dashboard, required STEM fields are checked before submission, including
whitespace-only fields. Entered values remain available after a calculation
fails so you can correct one field and retry. Invalid/unavailable tool catalogs
leave Calculate disabled with an explicit retry message; close and reopen the
panel to retry without reloading the whole page. Catalog requests are shared
while in flight and response shapes are checked before controls are initialized.
No calculation or mutation is automatically replayed.

### Daily development experiments (manual deployment)

Grove can draft and test a scoped improvement every day in a separate development
workspace, leaving the running application unchanged. Configure `improvement.json`
with an installed coding model and selected tasks, then enable the systemd user
timer with `daily_improvement.py --install-timer`. A local trusted Docker test image
is required. There are no automatic downloads, commits or deployments. Results and
review diffs live under `grove-data/improvement/`. See
[Daily improvement setup and limitations](docs/DAILY_IMPROVEMENT.md).

The daily runner includes a host-aware planner, persistent ranked backlog and
prior-experiment lessons. It compares unchanged reference tests against candidate
results without treating two passing runs as demonstrated improvement. Preview
its next priorities and model eligibility with `.venv/bin/python daily_improvement.py --plan`;
inspect the last run with `--status`. Known compact/standard models are excluded
from autonomous structured coding; capable (3B) is allowed but limited. The
coding-specialized Qwen 7B is a starting option if at least 8 GiB available RAM
is measured; 14B and 30B have 16 GiB and 24 GiB local floors respectively.
Models remain explicitly installed/configured; Grove never downloads or selects
one automatically. RAM is separate from external disk, and floors are not fit
or quality guarantees. See [exact model limits and routing](docs/DAILY_IMPROVEMENT.md#autonomous-model-eligibility-and-limitations).
Deployment remains manual.

Failed development candidates can now receive a test-driven repair (two total
attempts by default). Reports retain each attempt and the final source-relative
diff. Matching checkpoints can resume without overwriting their old workspaces;
explicit flaky-test detection and owner-selected held-out tests add evidence
without exposing held-out content to the model. Host-capacity ranking includes
readable container memory limits. These remain development experiments—not
automatic deployment or proof of improvement. See [the 20 bounded improvements](docs/BOUNDED_AUTONOMY.md).

Grove includes 103 fixed coding skills (including three bounded REA inspection skills) and 200 separate [fixed reasoning skills](docs/REASONING_SKILLS.md) in two sets for general questions, research and writing. Autonomous repairs now adjust tactics from recorded feedback — targeted repair, helper-tool authoring, configured model switching, restated minimal fixes — and hand edge cases to the owner with a structured handoff record; see [feedback tactics, owner handoff and self-built tools](docs/AUTONOMY.md#feedback-tactics-owner-handoff-and-self-built-tools). It can grow advisory coding skills from recorded experiment evidence. Vetted rules activate after evidence on two distinct UTC days; model-written suggestions require owner approval and cannot execute commands or grant permissions. Public plans can include assumptions, alternatives, decision criteria and risks, without exposing private model reasoning. The offline benchmark has 43 checks; 18 optional model probes cover logic, probability, evidence, coding, structured output, safety and planning. These do not establish parity with another chat model. Manage learned skills in **Activity → Grove skills & self-growth** or see [skills and owner controls](docs/CODING_SKILLS.md#evidence-backed-self-growth).

Open **Activity** in the dashboard header to follow autonomous experiments:
recorded planning summaries, source reads, model drafting, file updates, real
test-process arguments/output, repair attempts and review status. Live updates
can be paused. This is a read-only local activity viewer—not a shell or a view
of private internal reasoning. Shared preview does not expose local reports.

The Activity workspace also shows **What Grove is doing and why**: a concise
progress explanation with evidence, uncertainty and next steps, plus expandable
summaries for previous events. It shows the selected model and distinguishes
setup errors, failed launches, retry cooldowns and interrupted prior work. These
describe recorded execution facts; they are not private model thoughts and do
not add model inference calls.

Activity now includes persistent owner controls to pause/allow autonomous
experiments and set direction for the next model step. Pause is checked by host
code, not merely requested in a model prompt, and takes effect between steps.
It does not instantly kill operations already running. Activity distinguishes an
owner pause from automatic idle yields (dashboard activity, disabled idle work,
or unconfirmed inactivity); yields retain evidence and are not model failures.
Allow does not start a run or deploy changes. See the daily improvement guide for
CLI controls and limits.

### Registered cluster workers

Autonomous development can optionally distribute isolated tests and coding-model
inference to explicitly enrolled worker agents, including Raspberry Pis. There is
no discovery, remote shell, automatic installation, or deployment. Public coding
plans precede drafting; plans flagging possible harmful/disruptive impact stop for
owner review. This is not a guarantee that a model detects every risk. See
[Cluster setup, permissions and limits](docs/CLUSTER.md). No workers are enabled by
default; `cluster.example.json` contains placeholders, never real credentials.
General chat can also select a configured `cluster:installed-worker-tag` model;
its current message, bounded recent history and any grounding are sent only to a
registered worker advertising that tag. There is no local model fallback.

For easier cluster enrollment, `cluster_setup.py` can create a small worker source
bundle, prepare each owner-chosen Pi's TLS identity/private credentials/user
service, and import its private join file on the coordinator. The join command can
also configure remote coding inference and tests without editing JSON manually.
Run `cluster_setup.py doctor` for a read-only tool check. Setup does not scan or
self-install onto other machines, download packages/models, or enable deployment.
See the cluster guide's **Easier owner-run setup** section.

**Simplest cluster setup:** open **Activity → Add a machine**, download the worker
package, unpack it on the chosen Pi and run `python3 cluster_setup.py`. Follow the
guided prompts, securely return its private join file, then use **Add this worker**
in Activity. Optional model/test routing is selected in the UI—no JSON editing.
Host prerequisites still need provisioning; enrollment does not start jobs or
automatically enable the daily schedule.

The **Network** header button opens **Network & workers**: manually check enrolled
worker health/capabilities/resources, or explicitly scan a small private IPv4
range you administer on one TCP port. Discovery sends no credentials and never
auto-enrolls a machine. Open ports are unverified candidates, not trusted workers.
Shared preview cannot scan or inspect local registered workers.

### Idle background goals

The local dashboard now has **Conversation settings → Autonomous idle work & goals**
for persistent scoped goals, acceptance criteria, dependencies, priorities, and
resource admission budgets. The development workflow includes separate
reproductions, fresh-context review, repeated measurements, durable worker
receipts, artifact caching and release review bundles. A configured coding model
and isolated runner are required; routing checks each task's model and memory
requirements before launch, and an older unresolved candidate is not cleared by
a later failed attempt. Failed launches use one budget slot and retry only after
the cooldown; invalid configuration or an unavailable test runner does not burn
the day's budget. Deployment
remains manual. See
[idle autonomy: all 20 capabilities and operating limits](docs/AUTONOMY.md)
for setup, evidence commands, exact-scope maintenance and validation boundaries.


## Create complete development applications

Open **Create application** beside the existing coding tool. Start a Python CLI,
utility/library, or local web project; describe the intended behavior and
acceptance criteria, and optionally provide up to sixteen file paths. A runnable
starter requires no model. **Generate implementation** uses the selected coding
model to implement the request in a fresh development revision. You can edit
files, add/remove paths, restore retained revisions, inspect dependency manifests,
run the existing configured Docker tests, perform up to two test/repair
attempts, resume saved projects, and export a ZIP with instructions and evidence.
Nothing is automatically installed, launched or deployed.

REA 7.1.0 can optionally inspect JavaScript/Electron apps, .NET assemblies, SQLite
snapshots, Go/Rust binaries and native targets (through an owner-configured
provider) using the stateless static CLI surface — never executing the target.
The adapter uses the installed tool, not automatic `npx` downloads. See
[application creation and REA](docs/APPLICATION_CREATION.md) for setup,
[REA in Grove's coding skill set](docs/AUTONOMY.md#rea-in-groves-coding-skill-set)
for the operation table, and the [tool audit](docs/TOOL_AUDIT.md) for how Grove's
toolset maps to the agent's — including system auto-tuning.

### Internet-backed coding references and fact assessment

Grove can now save cited research from commit-pinned GitHub documents, exact-version
PyPI metadata and revision-linked Wikipedia introductions. Open **Internet lookup
→ Save sources and assess a claim**, or use `/research` in chat. Reuse saved IDs
in **Create application** as explicit coding references. An optional model
assessment must quote retrieved text and stays labeled as an opinion, not a
verified fact. This is persistent reference learning, not model-weight training.
Web access is on by default (`internet.enabled` in `settings.json`, manageable
from Conversation settings); set it to `false` to turn it off. See [internet research](docs/INTERNET_RESEARCH.md) for commands, privacy,
source limits and evidence caveats.

General research includes **built-in keyless web search** (DuckDuckGo, with
optional Brave/SearXNG adapters), **public HTTPS page reading**, and **PDF/DOCX
extraction with local scanned-PDF OCR**. The built-in Python Playwright browser
supports actions/assertions and automatically downloads Chromium on first use;
no separate Node/npm setup or search API key is needed. First-use download still
requires internet access and host browser libraries. OCR dependencies/models are
included in normal Python requirements and load only when needed. Task-driven
research ranks discovered sources by relevance, can retain up to three readable
sources and makes at most one bounded follow-up when evidence is limited. Model
assessment selects a relevant contiguous excerpt rather than always the start;
quotes are checked against the saved source. Research can continue application
generation in a new development revision. See [internet research](docs/INTERNET_RESEARCH.md) for
setup, resource limits and supported-platform caveats.
