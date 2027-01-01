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

Idle autonomy is **on by default under every profile, including this one** —
the profile deliberately does not set `GROVE_IDLE_AUTONOMY`. Set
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

- It does not block any feature, action or model type. That is the separate,
  restrictive **Pi Zero W** profile (`GROVE_PROFILE=zero`, see
  [PI_ZERO_W.md](PI_ZERO_W.md)), which exists for a 512 MB single core.
- It does not change model weights, conversations, libraries or job records.
- It does not reduce answer quality. Fewer threads means a slower answer, not a
  different one; the release note on decoding determinism in the main README
  still applies to `GROVE_ROLLING`, not to thread count.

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
