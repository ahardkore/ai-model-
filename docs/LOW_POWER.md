# Running Grove on a laptop or other modest PC

Grove's shipped defaults are chosen for a desktop or a 64-bit Pi 4/5. On a
two-core laptop, a convertible, a mini PC or a small Chromebook container those
same defaults can leave the fan running and the whole desktop sluggish, because
the decoding work, the BLAS threads and the idle background jobs all ask for
CPU at the same time.

Two things are available for that class of machine:

- **`grove_doctor.py`** measures this computer and prints what to change. It
  reads and measures only; it never writes a setting, a model or a file.
- **The low-power profile** (`GROVE_PROFILE=laptop`) changes *resource
  defaults*. It refuses nothing, deletes nothing and rewrites no model.

Neither of them is required. If Grove already feels fine, leave both alone.

## 1. Measure first

```sh
python grove_doctor.py            # the report, with copy-and-paste commands
python grove_doctor.py --json     # same data, for a bug report
python grove_doctor.py --no-probe # skip the short CPU sample and port check
```

The report covers:

| Section | What it answers |
| --- | --- |
| cpus / memory / load / cpu busy | Is the machine itself busy, and with how much headroom? |
| profile | Is a resource profile active, and which one? |
| idle jobs | May background development jobs start while you are away? |
| models / decoder | Which local models exist, and is the native decoder present? |
| grove-data | How much job state, log and checkpoint data has accumulated? |
| running / ollama | Is a second Grove process or a second model runtime competing? |

The **CPU sample** is taken twice from `/proc/stat` over about 0.4 s. On Windows
there is no stdlib equivalent, so the report says `not sampled` instead of
inventing a number; Task Manager's Details tab is the honest answer there.

## 2. Enable the profile

**Windows** — start Grove from the **Grove (low power)** shortcut the installer
adds, or create `grove-local.cmd` in the Grove folder:

```bat
rem %LOCALAPPDATA%\Programs\Grove\grove-local.cmd
set GROVE_PROFILE=laptop
```

`Grove.cmd` calls that file before starting, so the normal shortcut also picks
the setting up and upgrades keep it. To undo it, delete the line or the file.

Prefer the dashboard when Grove is already running: Conversation settings →
JSON config files → App settings holds the same setting as **Resource
profile** (`GROVE_PROFILE`) — restart-marked, because the profile is read
once at startup — along with the other variables this guide mentions
(inference threads, idle release, worker timeout, background priority).
Values saved there win over launch-environment variables, including any in
`grove-local.cmd`, so clear the script file if the two disagree.

The same file can also select the dedicated app window: add `set GROVE_APP=1`
and every launcher opens the dashboard in its own Edge/Chrome app window
(clean Grove-only profile — no tabs, address bar, or extensions) instead of
the default browser. The installer adds a **Grove app** shortcut that does
this for one launch; with neither Edge nor Chrome installed it falls back to
the default browser. The window choice changes only the shell: the Python
server, its models, and the dashboard page are the same either way, so pair
it with this profile when the machine itself is the bottleneck.

Two further memory safety valves apply on every host. Startup autotune caps
the Ollama context it assigns at 8192 tokens (16384 only for a Hailo-10H LLM
hat, whose memory is separate): chat only sends a few recent turns, so a
larger context buys nothing but a bigger KV cache that can swap a modest
machine into a freeze. Interactive chat likewise refuses a known Ollama
model whose published minimum RAM exceeds the RAM currently free, saying so
instead of thrashing. And on modest hosts the resident local engine is
released after five idle minutes by default (`GROVE_MODEL_IDLE_SECONDS`
overrides, including `0` to disable). The dashboard's **Release model**
button now also unloads Ollama models gracefully (`keep_alive: 0`) so their
RAM is freed without killing the Ollama server the chat depends on — ending
the whole Ollama process tree frees memory too, but takes every loaded
model down with it.

**macOS/Linux, by hand:**

```sh
GROVE_PROFILE=laptop .venv/bin/python dashboard.py
```

**systemd (user service):** `systemctl --user edit grove.service`, then add
`Environment=GROVE_PROFILE=laptop` under `[Service]` and restart the service.

## What the profile sets

Every value below is applied with `setdefault`, so anything the operator sets
before launch wins.

| Variable | Value | Effect |
| --- | --- | --- |
| `GROVE_INFERENCE_THREADS` | `1` | One decoding thread for native `.grove`, GGUF and Ollama chat, leaving a core for the server, the browser and the desktop. Thread count cannot change the decoded text. |
| `OPENBLAS_NUM_THREADS`, `OMP_NUM_THREADS`, `MKL_NUM_THREADS`, `NUMEXPR_NUM_THREADS` | `1` | Numerical libraries stop opening a thread per core; they are set before NumPy is imported. |
| `GROVE_MODEL_IDLE_SECONDS` | `300` | A resident model is released after five idle minutes. The next request reloads it (mmap'd, so cheap) and pays that latency once. |
| `GROVE_SPEECH_CACHE` | `0` | The Vosk model is not kept resident between microphone requests. |

Idle autonomy is **on by default under every profile** — the laptop tier
deliberately does not set `GROVE_IDLE_AUTONOMY`, and neither does the
`pi5-4gb` tight tier below; there, per-model RAM admission (tight floors)
decides what may run. Set
`GROVE_IDLE_AUTONOMY=0` to stop idle development jobs from starting, with or
without the profile, on any machine. The variable is read when the dashboard
decides whether to start the idle scheduler and is reported in `/status`
under `low_power.autonomy`. (A Pi Zero W still never runs idle jobs: see
`PI_ZERO_W.md`.)

### Windows background priority

Background workers (training, book import, analysis, evaluation, idle
improvement) ask the OS to run behind interactive work. On Linux that is
`nice +10`. Windows has no `nice`, so until this build the request silently did
nothing there and those workers competed head-on with chat. They are now placed
in the `BELOW_NORMAL` priority class (`IDLE` for increments of 12 or more), set
from `GROVE_BACKGROUND_NICE`. `GROVE_BACKGROUND_NICE=0` disables the adjustment
on either platform.

Priority is a hint. A background job can still occupy an otherwise idle core;
on a two-core machine you will notice it. Stop or avoid long training runs while
you need the machine.

## What the profile does not do

- The laptop tier does not block any feature, action or model type. The
  `pi5-4gb` tight tier below refuses exactly two things that cannot fit in
  about 2 GiB free — browser automation and an oversized GGUF — each with an
  explanation. The separate, most restrictive **Pi Zero W** profile
  (`GROVE_PROFILE=zero`, see [PI_ZERO_W.md](PI_ZERO_W.md)) exists for a
  512 MB single core.
- It does not change model weights, conversations, libraries or job records.
- It does not reduce answer quality. Fewer threads means a slower answer, not a
  different one; the release note on decoding determinism in the main README
  still applies to `GROVE_ROLLING`, not to thread count.

## Pi 5 with 4 GB: the `pi5-4gb` tight tier

A 4 GB Pi 5 typically has only about **2,000 MiB free** once the OS, desktop
and other services are accounted for (Pi OS Lite without a desktop leaves
closer to 3 GiB — the tier sizes itself from measured free RAM either way).
On small ARM hosts — a Pi 5 with at most 4.5 GiB RAM and no explicit
`GROVE_PROFILE` — the tight tier now engages **automatically**; set
`GROVE_PROFILE=default` to opt out. `/status.low_power` reports the active
profile either way. Grove's core is not the problem — on
the development host, importing the assistant and constructing it costs
about 23 MiB of RSS, and the dashboard reports its own live footprint as
`server_mib` in `/status` (plus `worker_mib` for a resident decoder). The
problem is everything that loads on top of it. The tight tier
(`GROVE_PROFILE=pi5-4gb`, aliases `pi5-4g` / `pi5-tight` / `tight`) keeps the
whole machine inside that budget:

```sh
GROVE_PROFILE=pi5-4gb .venv/bin/python dashboard.py
# systemd: Environment=GROVE_PROFILE=pi5-4gb under [Service], then restart.
# Or Conversation settings → JSON config files → App settings → Resource
# profile; that path is restart-marked, like the profile itself.
```

| Budget line | Tight-tier value | Why |
| --- | --- | --- |
| GGUF worker address space | dynamic: 1024–2048 MiB by free RAM | Sized at load time (`low_power.tight_gguf_cap_mib`): 2048 MiB when at least 2.6 GiB is free (Pi OS Lite — the 3B coder runs natively), 1536 at 1.7 GiB, else the 1024 floor. The general default (2048) would consume essentially all free RAM on a loaded Desktop image; a 0.6B-class Q4 GGUF (~400 MB) fits under any tier of the cap. |
| GGUF admission | file > ¾ of free RAM refused | llama.cpp maps the file, but a multi-GiB GGUF still pages the board into swap. The refusal names the alternatives (smaller GGUF, native model, or a remote `lamq:`/`ollama:`/`cluster:` model). |
| Browser automation | `GROVE_DISABLE_BROWSER=1` | Headless Chromium wants several hundred MiB before it renders anything. Text fetching still works; set `GROVE_DISABLE_BROWSER=0` to re-enable deliberately. |
| Idle autonomy | on, gated by tight RAM floors | The scheduler starts, but a coding model is admitted only when its tight floor fits measured free RAM (see the uncensored-coder notes below). Set `GROVE_IDLE_AUTONOMY=0` to switch idle jobs off entirely. When the local Docker test runner is missing, idle tests offload to an enrolled worker by default on this tier (`GROVE_IDLE_TEST_WORKERS=1`); with no enrolled worker it is a no-op. |
| Resident model idle release | 600 s (`GROVE_MODEL_IDLE_SECONDS`) | Memory goes back to the page cache ten minutes after the last answer instead of five. Two minutes made every return to chat pay a Pi-speed cold reload. |
| HTTP handler slots | 4 (`GROVE_HTTP_SLOTS`) | Leaves headroom for the single inference thread and the page cache. |
| Ollama residency | `GROVE_OLLAMA_KEEP_ALIVE=5m` | The model stays resident for five minutes after a request — enough for a normal conversation gap — then unloads. (The old `0` unloaded after every request; on this board each reload cost more than the RAM it saved.) |
| KV cache | `q8_0` (managed Ollama via `OLLAMA_KV_CACHE_TYPE`, GGUF via `GROVE_GGUF_CACHE_TYPE`); autotuned Ollama context capped at 2048, or 4096 when at least 2.6 GiB is free | KV at fp16 is the silent RAM cost — for a 3B model at 4096 tokens it can rival a small model's weights. Quantized KV halves it; the context cap bounds it. Small quality cost on very long contexts. |
| GGUF speculative decoding | off (`GROVE_GGUF_SPECULATIVE=off`) | Opt-in. `lookup` proposes tokens copied from the prompt (no second model); `draft` uses a small GGUF named by `GROVE_GGUF_DRAFT_MODEL`. Output is unchanged under greedy decoding. Costs: full-vocabulary logits (context × vocabulary × 4 bytes, refused above 256 MiB), the draft's own weights, and its own re-prefill on every step. Each request is logged to `grove-data/speculation-log.jsonl` with how many proposed tokens matched. Measure on your board with `gguf_speed_bench.py` before enabling. |
| Known Ollama tags | tight RAM floors substituted | Under this tier `model_profile()` swaps each known model's general floor for its tight floor (quantized KV, dynamic context cap, 5-minute residency), so chat admission, autonomy admission and routing all see one number. At ~2,000 MiB free: `compact` (1,000 MiB), the 0.5B coder (1,000), `standard` (1,600) and the 1.5B coder (1,536) fit; `capable` and the 3B coder (2,600 / 2,560 MiB) need a leaner board (e.g. Pi OS Lite). On a Hailo-10H hat the check is skipped: the weights live in the card's own 8 GB, not host RAM. |

What this leaves you on a 4 GB board: the dashboard, **Local tools**, the
bundled native `.grove` models, document packs and text fetching all run
comfortably; a compact Ollama model, one of the small uncensored coders
below, or a sub-1 GiB GGUF fits beside them;
and anything larger should be served from another machine — a `lamq:` URL,
an `ollama:` server, or an enrolled `cluster:` worker — so the weights never
enter this board's RAM at all (see the LAMQ section of
[Models and Training](../wiki/Models-and-Training.md#chat-models-via-lookatmyquant-lamq)).
Training, OCR and a desktop browser remain foreground choices that will
compete for the same 2 GiB; run them one at a time.

### Uncensored coders and idle autonomy on the tight tier

Three smaller abliterated Qwen2.5-Coder builds join the managed catalog
(dashboard → Install a chat model): **0.5B** (~400 MB download, a chat
and completion helper), **1.5B** (~1 GB, drafts small patches for
review) and **3B** (~2 GB, autonomy-capable). Their tight floors are
1,000 / 1,536 / 2,560 MiB. The 3B is the smallest uncensored coder
admitted for unattended idle coding, and it needs a leaner board (Pi OS
Lite headless frees the most) to clear 2,560 MiB free. The floor is
checked against measured free RAM at launch time, so an idle run simply
waits — `needs_model_setup` in the activity view — while the board is
busy, instead of swapping the machine to a standstill.

Idle autonomy needs no `improvement.json` edit for these installed
models: when a plan names no model, the scheduler resolves the smallest
installed autonomy-capable model from `settings.json` — the name the
dashboard registered on install — subject to the RAM floor above.
Naming `model` (or `routing_models`) in the plan still wins and is never
overridden; custom/unknown models still require explicit naming. One
gate remains deliberately operator-set: test execution needs the
isolated runner, so configure `GROVE_CODE_TEST_IMAGE` with a trusted
local Docker image, or mark a task `"test_mode": "static"` for static
checks only. Until then the activity view reports
`needs_runner_setup` with the reason. `/status` also reports
`idle_autonomy.enabled` and whether the scheduler thread is running.

### Getting a better model into the same 2 GiB

The tier above stops Grove wasting RAM; these reclaim RAM from the board
and the runtime, in roughly the order they pay off on a 4 GB Pi 5:

- **Run headless (Pi OS Lite, no desktop).** The dashboard is served to a
  browser on any machine, so the Pi itself needs no display stack — a
  desktop image idles with hundreds of MiB more than Lite and hands that
  to the model instead.
- **Check where swap lives** (`swapon --show`). Swapping to the SD card is
  the freeze this profile exists to avoid; zram (compressed swap in RAM,
  via `zram-tools` or `systemd-zram-generator`) turns overflow into
  ~3:1-compressed RAM instead of SD thrash.
- **NVMe over SD** (PCIe HAT). GGUF weights are memory-mapped: on cache
  misses, pages come from storage. NVMe turns model paging from
  seconds into milliseconds and removes SD wear as a side effect.
- **Give the decoder threads back.** The tier inherits the laptop
  profile's single inference thread (for desktop coexistence). Headless,
  `GROVE_INFERENCE_THREADS=3` costs bandwidth, not RAM, and is
  noticeably faster at prefill.
- **Put the weights on a Hailo-10H hat** if you are buying hardware
  anyway: the model lives in the card's own 8 GB (up to ~6B-class HEF
  LLMs via `hailo-ollama`, which Grove already routes to), and the host
  RAM admission check is skipped for it. It uses the PCIe lane, so it
  trades against the NVMe HAT above — stacking HATs exist, check yours.
- **Spend RAM only when the question needs it.** Auto chat routing can
  keep quick turns on the small local model and send hard categories to
  a remote `lamq:`/`cluster:` model whose weights never enter this
  board's RAM at all.

## If it is still slow

In rough order of how much each usually matters on a small laptop:

1. **Close the second runtime.** Grove's managed Ollama is Linux-only; on
   Windows you install Ollama yourself. One runtime with one loaded model is the
   intended setup — two compete for the same cores and RAM.
2. **Use a smaller `.grove` model.** Time per token grows with model size.
   `Grove-Nano`, `Grove-Micro` and `Grove-Lite-Q4` are the small ones.
   When even the small chat models swap, move inference off the box: a
   `lamq:` model served by `lamq serve` on a Mac/NVIDIA machine (locally
   under a capped `--preset`, by URL, or enrolled with
   `cluster_setup.py worker --backend lamq`) keeps only the streamed reply
   in this machine's RAM. See the LAMQ section of
   [Models and Training](../wiki/Models-and-Training.md#chat-models-via-lookatmyquant-lamq).
3. **Make sure the native decoder is current.** Windows installers before this
   build compiled `grove.exe` with `-O2`; it is now `-O3`, like the Linux build.
   On one x86-64 host, 64 tokens of Grove-Plus took 103 ms against 33 ms, with
   byte-identical output. Reinstalling or upgrading Grove replaces the binary.
4. **Give the model a context you actually need.** Ollama's `ollama_context`
   and the GGUF context both raise cost per token.
5. **Stop background training.** Studio training and book imports are
   foreground choices; they do not run by themselves unless idle autonomy is on.
6. **Windows Security.** Real-time scanning adds a cost to every write under
   `grove-data/`. Excluding the Grove folder (Windows Security → Virus & threat
   protection → Exclusions) is a common fix for a slow dashboard; it also
   reduces protection for those files, so decide deliberately.
7. **Keep the browser tab visible or closed.** A hidden tab stops polling, but
   a visible one keeps a 15 s status loop running; that is cheap, yet on a
   nearly full machine nothing is free.

## Related settings

- `GROVE_HTTP_SLOTS` (1–64, default 8) caps concurrent request handlers. When
  every slot is busy, Grove now answers `503` with `Retry-After` instead of
  dropping the connection, so the browser shows a retryable error rather than a
  failed page load.
- `GROVE_WORKER_TIMEOUT` (5–3600 s) bounds one native decode. Raising it hides
  a slow machine behind a longer wait; it does not make it faster.
- `GROVE_ALLOWED_HOSTS` / `GROVE_BIND_HOST` are access controls, not tuning.
- The main README documents the defaults this profile adjusts, including status
  polling intervals, scheduling priorities and memory reporting.
