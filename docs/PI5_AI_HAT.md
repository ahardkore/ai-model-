# Raspberry Pi 5 (4 GB) with a Raspberry Pi AI HAT (Hailo)

This page is for a **Pi 5, 4 GB of RAM, 64-bit Raspberry Pi OS**, fitted with
(or about to be fitted with) a Raspberry Pi **AI HAT** — the Hailo PCIe
accelerator. It covers three things:

1. What Grove runs on the **Pi 5 alone** (no hat).
2. What the **AI HAT adds**, and why the two HAT families are very different.
3. **How to set up both configurations** and switch between them.

Everything here is stdlib-friendly and respects Grove's existing profiles
(see `docs/LOW_POWER.md`). Hailo support is *detection and routing only* — Grove
does not bundle Hailo drivers, HEF models, or the `hailo-ollama` server. Those
come from Raspberry Pi / Hailo; Grove just finds the hat and points chat at the
right endpoint.

> This is **not** the Pi Zero W edition. That is a 32-bit ARMv6, inference-only
> build described in `docs/PI_ZERO_W.md`. The Pi 5 uses the normal 64-bit
> `./install.sh`. If you also have a Zero W, read that page for it.

---

## 1. What runs on the Pi 5 4 GB with no hat

The Pi 5 is a normal 64-bit ARM machine, so the full standard stack installs
and runs:

- **Native `.grove` models** — decoded by the C++ `grove` binary that
  `install.sh` builds (`g++ -O3 -fopenmp grove.cpp native.cpp`). This is the
  fast offline path and the default for bundled models.
- **NumPy `.npz` models and training** — all in-process on the four Cortex-A76
  cores.
- **GGUF chat models** — via the GGUF worker (llama.cpp-style) on the CPU.
- **Ollama chat models** — Grove talks to an upstream Ollama on
  `127.0.0.1:11434`. On the Pi this is CPU inference; see the speed guidance
  below.
- **OCR** — RapidOCR / ONNX Runtime on the CPU.
- **Browser research** — Playwright.
- **Voice** — Vosk (offline) speech recognition; Kokoro-style TTS where used.

The only real constraint is **4 GB of RAM**. The board shares it between the
OS, the browser, Grove, and the model. Practical guidance:

- **1B-class LLMs fit comfortably** (e.g. `gemma3:1b`, `llama3.2:1b`,
  `qwen2.5:1.5b`). Expect roughly **~10–11 tokens/s** for 1B and **~5 tokens/s**
  for 3B at Q4 on the CPU; memory bandwidth (~17 GB/s on the Pi 5) is the cap,
  not the cores.
- **3B+ wants 8 GB.** It will page or get OOM-killed on a 4 GB board. If you
  need 3B, run it on the **Hailo-10H hat** (below) or step up to an 8 GB Pi 5.
- **Keep context short**, use **active cooling + NVMe** for sustained loads, and
  let the resident model **idle-release** (below).
- **On the 4 GB board specifically**, a Pi 5 typically has only about
  2,000 MiB free. Use the tighter profile there —
  `GROVE_PROFILE=pi5-4gb` — which caps the GGUF worker at 1024 MiB, disables
  browser automation, defaults idle autonomy off and refuses models that
  cannot fit. See [LOW_POWER.md](LOW_POWER.md#pi-5-with-4-gb-the-pi5-4gb-tight-tier).

### Low-power / modest-host profile for the Pi 5 4 GB

`GROVE_PROFILE=laptop` (alias `pi5`, `low-power`, `eco`, …) sets conservative
defaults without blocking anything:

- one decoding thread (`GROVE_INFERENCE_THREADS=1`),
- releases the resident model after 5 idle minutes
  (`GROVE_MODEL_IDLE_SECONDS=300`),
- no speech model held resident (`GROVE_SPEECH_CACHE=0`).

Idle autonomy stays **on** under this profile (autonomy is on by default
everywhere; `GROVE_IDLE_AUTONOMY=0` stops it explicitly).

```sh
GROVE_PROFILE=laptop .venv/bin/python dashboard.py
```

Diagnose a sluggish board with `python grove_doctor.py` (see the bottom of this
page for what the AI HAT lines look like).

---

## 2. What the AI HAT adds

There are **two different HATs** and they are not interchangeable:

| | **AI HAT+** | **AI HAT+ 2** |
|---|---|---|
| Chip | Hailo-8 / Hailo-8L | Hailo-10H |
| Peak | 13–26 TOPS | 40 TOPS |
| Onboard RAM | none (uses Pi RAM) | **8 GB on the card** |
| Vision (HEF) | yes | yes |
| **LLMs** | **no** (vision only) | **yes** (up to ~6B params) |
| apt package | `hailo-all` | `hailo-h10-all` |

`hailo-all` and `hailo-h10-all` are **mutually exclusive** — you cannot install
both. Pick the package that matches the board you bought.

> **OS requirement:** the **AI HAT+ 2 (Hailo-10H) needs Raspberry Pi OS
> *Trixie* (Debian 13)**. Bookworm is **not** supported by `hailo-h10-all`.
> The AI HAT+ (8/8L) does work on Bookworm. `install.sh` detects this and
> refuses the 10H package on Bookworm rather than failing mid-install.
>
> **Throughput:** for full speed on the 10H, opt into PCIe Gen 3 — add
> `dtparam=pciex1_gen=3` to `/boot/firmware/config.txt` and reboot. Verify with
> `hailortcli fw-control identify` (look for `Device Architecture: HAILO10H` and
> an 8 GT/s link).

### What the hat does and does not accelerate

- **Hailo-8 / 8L (AI HAT+):** runs **vision** models (YOLO, pose, segmentation,
  …) compiled to **HEF** by the Hailo Model Zoo / `hailo` tools. It **cannot**
  run language models.
- **Hailo-10H (AI HAT+ 2):** runs **both** vision HEFs **and LLMs/VLMs** up to
  roughly 6B parameters. The model lives in the **8 GB on the card**, not in the
  Pi's 4 GB — so a 3B/6B LLM that would never fit on the bare Pi 5 runs here
  with the Pi's RAM free for the OS, browser and Grove.

**Neither hat accelerates any of Grove's existing CPU paths.** These keep
running on the Pi's Cortex-A76 cores *whether or not a hat is fitted*:

- the native `.grove` decoder (`grove` / `grove.so`),
- NumPy training and `.npz` models,
- GGUF on the CPU,
- RapidOCR / ONNX Runtime,
- Vosk speech.

So "expand it to run with and without the hat" means: the same Grove install
runs in both modes; the hat is an **extra accelerator** you route specific work
to, not a replacement for the board.

### Is the AI HAT worth it for Grove? (short answer)

**It depends on what you want Grove to do.**

- **Yes, it helps** if you want **LLMs bigger than ~1B** (3B/6B) on your 4 GB Pi
  without OOM — that is the Hailo-10H (AI HAT+ 2) specifically. The model lives
  in the card's 8 GB, so the Pi's RAM and four cores stay free for Grove, the
  browser and the OS. It also runs **vision** models (object detection, pose,
  segmentation) far faster and cooler than the CPU.
- **No, it does not help** Grove's *core* workloads: the **native `.grove`
  decoder**, **NumPy training**, **GGUF chat on the CPU**, **OCR** and **Vosk**
  all stay on the Pi's Cortex-A76 cores whether or not a hat is fitted. If you
  only use Grove's bundled offline models and training, the hat is idle silicon.
- **The 8/8L (AI HAT+) is the weakest fit for Grove:** it is **vision only**,
  so it accelerates nothing Grove does by default (chat/training). Only grab one
  if you plan to run Hailo vision pipelines of your own.

**Costs to weigh:** the 10H needs **Raspberry Pi OS Trixie** (not Bookworm),
wants **PCIe Gen 3** tuning, runs a **separate** `hailo-ollama` server, and uses
**HEF models** (not GGUF, not the upstream `ollama` CLI) with a **smaller model
catalog** than Ollama's. You are adding a second inference stack to maintain.

**Bottom line:** buy the **AI HAT+ 2 (Hailo-10H)** if you specifically want
bigger local LLMs or vision on the Pi; otherwise the bare Pi 5 4 GB runs Grove
fine and the hat adds complexity without speeding up what Grove already does.

### How Hailo serves LLMs

The Hailo-10H does **not** run the upstream `ollama` binary and does **not** use
GGUF. Hailo ships an **Ollama-API-compatible server, `hailo-ollama`**, which
serves **pre-compiled HEF language models** (e.g. `qwen2:1.5b`,
`llama3.2:3b`). It listens on **`127.0.0.1:8000`** (not 11434) and speaks the
same `/api/chat`, `/api/pull`, `/api/tags` surface as Ollama. You start it
yourself (`hailo-ollama` / a `hailo-ollama.service`); Grove then points its
`ollama:` chat at it.

---

## 3. Setting up both configurations

### Step A — install Grove on the Pi 5 (either way)

```sh
git clone <grove> && cd ai-model-
./install.sh            # builds grove/grove.so, creates .venv, pip installs
.venv/bin/python dashboard.py   # http://127.0.0.1:8080
# optional: ./install.sh --service   (user systemd)
```

This is the same on a bare Pi 5 and on one with a hat fitted.

### Step B — install the Hailo software (standard on the Pi 5)

On a Pi 5 the Hailo install is now part of Grove's installer. With a hat
**fitted**, `./install.sh` auto-detects the chip from its PCI vendor/device id
(`0x1e60`, device `45c4`=10H / `2864`=8) and installs the matching, mutually
exclusive package (`hailo-h10-all` or `hailo-all`):

```sh
./install.sh            # detects a fitted AI HAT and installs its driver/runtime
```

If you prefer to choose explicitly, or to install before the hat is attached:

```sh
./install.sh --hailo            # same auto-detect, but works from any arg position
./install.sh --hailo-10h        # force the Hailo-10H (AI HAT+ 2) stack
./install.sh --hailo-8          # force the Hailo-8/8L (AI HAT+) stack
```

On a Pi 5 **with no hat fitted** and no `--hailo*` flag, the installer prints a
note and moves on — it never guesses which package to install.

Verify the chip is seen:

```sh
hailortcli fw-control identify     # reports HAILO8 / HAILO8L / HAILO10H
ls /dev/hailo*                     # driver node present
```

Grove detects all of the above automatically (`hailo_hat.detect()` checks
`hailortcli`, then `/dev/hailo*`, then the Hailo PCI vendor id `0x1e60`).

### Step C — for LLMs on the Hailo-10H, start `hailo-ollama`

```sh
hailo-ollama           # Ollama-API server on 127.0.0.1:8000
# pull a HEF LLM (names differ from Ollama's GGUF tags):
hailo-ollama pull qwen2:1.5b
```

Grove does **not** start this server. You run it, then either tell Grove to
use it or let autonomous mode choose it for you (next section). Vision HEFs
are used by Hailo's own vision tooling; Grove's chat only talks to the LLM
server.

---

## 4. Pointing Grove at the right endpoint

Grove's `ollama:` chat default is upstream Ollama on `127.0.0.1:11434`. It
moves to the Hailo LLM server (`127.0.0.1:8000`) only for a stated reason:
**you ask**, **you pin the port**, or **autonomous mode decides on its own**
(below). The reason is always reported as `llm_decision` in the hat profile
(`grove_doctor.py --json`, dashboard status), so the choice is never silent.
All of these are read by `hailo_hat`:

| Goal | Setting | Effect |
|---|---|---|
| Force the **hat path** on (or off) regardless of detection | `GROVE_HAILO=on` / `off` | Bypass the hardware probe. `off` makes a Pi with a fitted hat run CPU-only — this is how you test "without the hat" on a board that has one, and it also disables the autonomous choice below. |
| Use the **Hailo LLM server** for `ollama:` chat | `GROVE_HAILO_LLM=1` | Switches the chat endpoint to `127.0.0.1:8000`, but **only when the fitted chip is LLM-capable** (10H). On a vision-only 8/8L, `GROVE_HAILO_LLM=1` is ignored so chat stays on upstream Ollama. |
| **Decline** the Hailo LLM server | `GROVE_HAILO_LLM=0` | Explicit veto. Chat stays on upstream Ollama and autonomous mode must not choose the hat against your instruction. (`auto`/unset means "no explicit stance".) |
| Pin the **exact endpoint** | `GROVE_OLLAMA_HOST` / `GROVE_OLLAMA_PORT` | Always wins over every row above, including autonomy. `GROVE_OLLAMA_PORT=8000` points chat at `hailo-ollama`; `GROVE_OLLAMA_HOST` lets you reach a server on another host. |
| Let **autonomous mode decide** | *(no `GROVE_HAILO_LLM` flag)* | When idle autonomy is allowed (see below), no explicit port is pinned, the operator has not declined (`GROVE_HAILO_LLM=0`), and the fitted chip is a 10H, Grove routes `ollama:` chat to `hailo-ollama` on its own — no `GROVE_HAILO_LLM=1` needed. |

Precedence, highest first: `GROVE_OLLAMA_PORT` → `GROVE_HAILO=off` /
vision-only chip → `GROVE_HAILO_LLM=0` decline → `GROVE_HAILO_LLM=1`
request → autonomous decision → upstream Ollama `:11434`.

> **Autonomy is on by default.** "Autonomous mode allowed" means the same
> gate the dashboard uses for idle jobs (`low_power.autonomy_allowed()` and
> never on a Pi Zero W), and it is satisfied by default under every profile,
> including the recommended `GROVE_PROFILE=pi5`/`laptop` Pi 5 setup — so a
> fitted 10H is chosen automatically unless you opt out. Set
> `GROVE_IDLE_AUTONOMY=0` to stop idle jobs (and the autonomous hat choice),
> or `GROVE_HAILO_LLM=0` to veto only the hat choice. An explicit
> `GROVE_OLLAMA_PORT` overrides everything.

Examples:

```sh
# Pi 5 alone, or a hat you want to ignore for chat:
GROVE_PROFILE=laptop .venv/bin/python dashboard.py

# Pi 5 + Hailo-10H, chat on the hat's LLM server:
GROVE_PROFILE=laptop GROVE_HAILO_LLM=1 .venv/bin/python dashboard.py

# Same, but explicit (handy in systemd or a container):
GROVE_OLLAMA_PORT=8000 .venv/bin/python dashboard.py

# Let autonomous mode decide on its own — this is the default (autonomy
# is on under every profile, including pi5/laptop):
.venv/bin/python dashboard.py

# Turn the autonomous choice off explicitly (all idle jobs stop too):
GROVE_IDLE_AUTONOMY=0 .venv/bin/python dashboard.py

# ...and autonomy never overrides an explicit decline of the hat:
GROVE_HAILO_LLM=0 .venv/bin/python dashboard.py

# Test "without the hat" on hardware that physically has one:
GROVE_HAILO=off .venv/bin/python dashboard.py
```

`ollama88.py` now reads the host/port through `hailo_hat.ollama_endpoint()`, so a
single environment switch reroutes chat with no code change.

---

## 5. `grove_doctor.py` with a hat

`python grove_doctor.py` now reports the hat and folds it into its
recommendations. On a Pi 5 4 GB with a Hailo-10H it adds lines like:

```
  ai hat            Hailo-10H (hailo-10h), active, LLM-capable
                     apt package: hailo-h10-all
```

and, if the hat can run LLMs but Grove is still aimed at upstream Ollama, a
recommendation:

```
Suggested next step (apply one line, then restart Grove):
  ...
  N. A Hailo-10H hat is fitted but Grove still talks to upstream Ollama.
       GROVE_OLLAMA_PORT=8000
```

A vision-only (8/8L) hat shows `vision only` and never suggests the LLM switch,
because those chips cannot serve language models. The suggestion is also
suppressed when autonomous mode has already chosen the hat (the summary then
shows an `llm endpoint: hailo-ollama :8000 (autonomous decision)` line) and
when you explicitly declined it with `GROVE_HAILO_LLM=0`. Run `python
grove_doctor.py --json` for the machine-readable view (the `hailo_hat` block,
including `llm_decision` and `llm_via_autonomy`, is also in `hardware.report()`
and in the dashboard status response).

---

## 6. Quick decision table

| You have | Want to run | Do this |
|---|---|---|
| Pi 5 4 GB, no hat | chat up to ~1B | default install; `GROVE_PROFILE=laptop` |
| Pi 5 4 GB, no hat | 3B+ chat | not on 4 GB — step to 8 GB Pi or add a Hailo-10H |
| Pi 5 4 GB + AI HAT+ (8/8L) | vision HEFs | `sudo apt install hailo-all`; vision tooling uses the hat |
| Pi 5 4 GB + AI HAT+ 2 (10H) | vision + 3B/6B LLMs | `sudo apt install hailo-h10-all`; run `hailo-ollama`; `GROVE_HAILO_LLM=1`, or simply let autonomy choose it (the default; `GROVE_IDLE_AUTONOMY=0` turns that off) |
| Pi 5 4 GB + any hat | ignore the hat for chat | `GROVE_HAILO=off` (or `GROVE_HAILO_LLM=0` to veto only the autonomous LLM choice) |

---

## Implementation notes (for contributors)

- `hailo_hat.py` is **stdlib-only** and imports before NumPy. `detect()` is
  cached; tests patch its probes (`_hailortcli_arch`, `_device_present`,
  `_pci_devices`/`_pci_arch`, `_pci_present`) rather than touching `/sys`.
- Detection uses the real **Hailo PCI vendor id `0x1e60`** with device ids
  `45c4`→10H and `2864`→8/8L, readable from sysfs before any driver loads.
  (An earlier vendor guess of `0x1ee4` was wrong and has been corrected.)
- `parse_hailo_arch()` is a pure mapping from `hailortcli` text → architecture
  id, so it is unit-tested without hardware.
- `install.sh` installs the Hailo stack **standard on the Pi 5**: `--hailo`
  auto-detects a fitted card via PCI ids and installs the matching package
  (and refuses `hailo-h10-all` on Bookworm); `--hailo-10h`/`--hailo-8` choose
  explicitly. A Hailo apt failure never aborts the Grove install.
- `hardware.report()` gains a `hailo_hat` key; `dashboard.status()` adds the
  same; `grove_doctor.py` surfaces the hat and the LLM-switch recommendation.
- Autonomous mode may choose the hat LLM itself: `hailo_hat.autonomy_allowed()`
  lazily reuses the dashboard's exact gate (`low_power.autonomy_allowed()` and
  not Pi Zero) so there is one definition of the policy. `llm_via_autonomy()`
  / `llm_decision()` (`explicit-port`/`operator`/`autonomy`/`none`) report
  why chat uses `:8000`; `GROVE_HAILO_LLM=0` is an explicit decline that
  vetoes the autonomous choice, and an explicit `GROVE_OLLAMA_PORT` still
  wins over everything.
- `ollama88.py` sends `ollama:` chat to `hailo_hat.ollama_endpoint()` instead of
  the hardcoded `127.0.0.1:11434`.
- Tests: `tests/test_hailo_hat.py` (mirrors `tests/test_low_power.py`).
- The `pi5` alias was added to `low_power.ALIASES` so `GROVE_PROFILE=pi5` is
  equivalent to `laptop` (same modest-host defaults).
