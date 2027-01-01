# Grove on a Raspberry Pi Zero W

The original Pi Zero W is a 2017 board: a single-core 1 GHz ARM1176 (ARMv6,
**32-bit only**), 512 MB of RAM shared with the GPU, and SD-card storage. The
standard Grove install targets 64-bit Raspberry Pi OS and expects a browser,
OCR, NumPy training and a GGUF/Ollama chat model. None of that fits here.

This edition is the same repository with a profile that makes the board
usable: **inference-only chat and local tools**, one native decoder built for
ARMv6, no PyPI wheels, and limits chosen so the dashboard survives on 512 MB.

## Getting it

The Zero W has its **own download**, so it cannot be confused with the 64-bit
Pi or Windows installers:

| Release | Contains | For |
| --- | --- | --- |
| `grove-zero-w-v<version>` | `grove-zero-w-<version>.tar.gz` (23.9 MB, every model below 1 MiB), `install-zero-w.sh`, sha256 | this board |
| `grove-v<version>` | Windows setup, 64-bit Pi archive, `install-pi.sh` | Zero 2 W, Pi 4, Pi 5, PC |

```sh
tar xzf grove-zero-w-<version>.tar.gz
cd <extracted folder>
sh install-zero-w.sh              # loopback only, systemd user service
sh install-zero-w.sh --lan        # also reachable from your LAN (no password)
sh install-zero-w.sh --dry-run    # show the plan, change nothing
```

Nothing is copied in, nothing is downloaded, and no venv or pip is involved:
the archive already carries the 17 models this board can load.

### What the bundled models are, and are not

They are this project's own tiny models — character-level predictors trained
on a small, fully synthetic corpus (`foundation.py`, about 2 KB of text).
There is no safety or refusal training in that pipeline and the native path
sends no system prompt, so **nothing in them is filtered**. They are also not
chat models: asked "how do I pick a lock?" the answer is `wold`. Use
**Local tools** for maths, units, dates, reminders and the fact table; treat
the models as a decoder you can watch run on the board.

Nothing bigger can be shipped here. The 1 MiB ceiling is a decode-speed limit
for the ARM1176 (no NEON), not RAM: a 135M-parameter model in Q4 is ~90-100 MB,
needs llama.cpp built for ARMv6, and would produce a few tokens per second,
while a 0.5B model does not fit in 512 MB at all.

## What you need

- **Raspberry Pi Zero W** (not Zero 2 W, not Zero v1.3 without wireless —
  both work with the normal installer instead).
- **32-bit Raspberry Pi OS Lite**, Bullseye or Bookworm. The Zero W cannot run
  a 64-bit kernel; `install.sh` will refuse and `install-zero-w.sh` checks for
  `armv6l`.
- A **4 GB or larger SD card** (A1 class if you can) and a power supply that
  actually delivers 5 V: this board browns out under chat load with a weak
  charger.
- `g++` for the one-time native build: `sudo apt install -y build-essential`.
- A **`settings.json`**. A clone has one; the installer writes a minimal one
  when you start from a release archive, and never overwrites an existing file.
- A **small `.grove` model** in `models/`. The Zero W release above has them;
  a `git clone` has them too. Plain `grove-v<version>` archives leave `models/`
  out, so copy `Grove-Nano`, `Grove-Micro` or `Grove-Lite-Q4` in first — the
  installer stops with that message before it starts compiling. To build a
  self-contained archive yourself:
  `python ai-model-deliverables/packaging/build_release.py --source . --version 1.2.3 --out releases-build --with-models --model-count 0 --prefix grove-zero-w`
  (`--model-count 0` = every model under the 1 MiB `pi_zero` ceiling; the
  default picks one per family instead).

## What works

| Feature | Notes |
| --- | --- |
| Dashboard chat and history | `dashboard.py`, one model in RAM at a time |
| Local tools | maths, units, dates, reminders, facts, project workspace |
| Native `.grove` models | all 17 up to 1 MiB: Nano, Micro, Lite, Lite-Q4, Pocket, Reader, Facts, Distilled (4.6 MB, shipped in the Zero W release) |
| Terminal assistant | `python3 assistant.py --model 'Native · Grove-Lite-Q4-v0.4'` (interactive console, Ctrl-D to exit) |
| Book import | text, EPUB and text-based PDF (needs the optional `pypdf`) |
| Status panel | RAM, load, temperature, timings, release-model button |
| Idle release | the resident model is dropped after 60 s idle |

## What does not work, and why

These answer with an explanation instead of failing obscurely
(`pi_zero.blocked_action` and `pi_zero.check_model`):

- **Training, evaluation, comparison, indexing** — needs NumPy; a single
  training step at this size would also take hours on one ARMv6 core.
- **NumPy `.npz` models** (Potion, Intent, School, Arithmetic, …) — no NumPy
  in this build, and loading those weights is too much for 512 MB.
- **GGUF and Ollama chat models** — llama.cpp and the managed Ollama runtime
  have no ARMv6 build; a chat model would not fit in RAM anyway.
- **Browser research** — the bundled Chromium plus Playwright has no ARMv6
  support (and would not fit).
- **OCR** — RapidOCR/OpenCV have no ARMv6 wheels.
- **Background autonomy and idle improvement jobs** — they would compete with
  chat for the only CPU core.
- **Voice** — Vosk has no ARMv6 wheel and must be compiled from source; it is
  not installed by this edition. Microphone dictation is expected to be far
  too slow on this board to be pleasant.

## How the profile actually changes behaviour

Everything hangs off `pi_zero.py`, which is standard library only so it can be
imported before any numerical code:

- **Detection.** The board is matched from the device-tree model string and
  must be the original "Zero W" with a non-`aarch64` kernel. A Pi Zero 2 W, a
  Pi 4, or a 512 MB container is *not* matched by accident. `GROVE_PROFILE=zero`
  forces the profile on (used by the service unit, the tests and non-Pi boards).
- **Environment defaults** (`pi_zero.configure`, applied by
  `cpu_policy.configure_cpu_threads`, which every entrypoint already called):
  `GROVE_INFERENCE_THREADS=1`, `OMP/OPENBLAS/MKL/NUMEXPR_NUM_THREADS=1`,
  `GROVE_MODEL_IDLE_SECONDS=60`, `GROVE_SPEECH_CACHE=0`. Your own values win.
- **Model guard.** `assistant.load_engine` refuses anything over 1 MiB, plus
  every `.npz`, `.gguf` and `ollama:` model, with a message naming a model that
  does fit. `worker.discover` never advertises them in the first place.
- **Dashboard limits.** Idle autonomy disabled, OCR refused at upload time,
  and the systemd unit caps the
  whole service at `MemoryHigh=320M`/`MemoryMax=384M` so the kernel, SSH and
  the SD card still have room. The dashboard reports that cap as its available
  memory and keeps its own budget under it.
- **Native decoder.** `grove.cpp` used to reject any runtime where
  `sizeof(size_t) < 8`, which made every 32-bit build fail. The dimension and
  allocation products are now validated in 64-bit arithmetic and each matrix is
  bounds-checked, so the same model file loads on ARMv6 and on a 64-bit host
  with identical output. `tests/test_pi_zero.py` compares both builds when the
  host has `gcc-multilib`. The build omits `-fopenmp`: there is one core, so
  the parallel loop is pure overhead.

## Measured footprint

Taken with the code in this repository, dashboard under `GROVE_PROFILE=zero`,
models released after idle:

| | |
| --- | --- |
| dashboard process | ~30 MB RSS at start, ~38 MB after 40 conversations, flat afterwards |
| decoder process | 2–4 MB resident per allowed model (Standard would be ~7 MB) |
| file descriptors | 7 idle, 9 while a model is resident, back to 7 after release |
| threads | 2 when idle, one more per in-flight request (no growth over 40 requests) |
| child decoders | exactly one while a model is loaded, none after the idle release |
| disk | 24 MB extracted (20 MB archive); the compiled decoder is 71 KB |

Those figures come from an x86-64 host running the same code paths; the
allocations are the same arrays, so a Zero W lands in the same range. What it
will *not* match is speed: measure decoding on the board itself.

## Knobs

The installer writes these into the service unit; set them yourself if you
start `dashboard.py` by hand. Every one of them also exists on a normal
install, so nothing here is Zero-W-specific magic:

| Variable | Zero W default | Meaning |
| --- | --- | --- |
| `GROVE_PROFILE` | `zero` | force the profile (also how the tests and non-Pi boards opt in) |
| `GROVE_BIND_HOST` | `127.0.0.1` | `0.0.0.0` serves the network; use `--lan` instead of editing this by hand |
| `GROVE_ALLOWED_HOSTS` | loopback only | comma-separated `Host` headers to accept, e.g. `grove.lan:8080` |
| `GROVE_HTTP_SLOTS` | `8` | concurrent request handlers; lowering this breaks the browser's parallel asset loads |
| `GROVE_INFERENCE_THREADS` | `1` | inference threads (there is only one core) |
| `GROVE_MODEL_IDLE_SECONDS` | `60` | drop the resident model after this long idle |
| `GROVE_WORKER_TIMEOUT` | `300` | seconds allowed for one native response (the desktop default is 120; ARMv6 needs longer) |
| `GROVE_ROLLING` | on | `0` restores the old past-the-window behaviour: renumbered positions and a full window re-encode per token (byte-identical to the previous decoder's output, 40–230× slower per token) |

`GROVE_PROFILE=off` (or `default`) turns the profile off even on a real Zero W,
if you deliberately want the unrestricted behaviour.

## Starting and using it

```sh
sh install-zero-w.sh --lan
systemctl --user start grove.service
journalctl --user -u grove -f
```

Then open `http://<hostname>.local:8080` from another device on the network.
Without `--lan` the dashboard only listens on `127.0.0.1`; reach it with

```sh
ssh -N -L 8080:127.0.0.1:8080 pi@<pi>
```

The user service needs `sudo loginctl enable-linger "$USER"` to stay up when
nobody is logged in.

**There is no password on the dashboard.** `--lan` only adds the Pi's own
names and addresses to the accepted `Host` headers (no wildcard), so it does
not protect anything: anyone who can reach the port can chat and read the
conversation history in `assistant.db`. Use `--lan` on a trusted network only,
or keep the default and tunnel over SSH.

## Joining a cluster as a worker

The shortest way: `sh install-zero-w.sh --worker`. It builds the decoder, creates the worker
(id from the host name, native models, no Docker), and switches the board to worker mode, so
the local dashboard is stopped and does not start at boot. Switch back at any time with
`python3 cluster_setup.py mode local`.

Replies are limited to 256 characters on a worker. A reply that hits that limit is cut back to
its last complete sentence, and the coordinator asks for no more than the worker advertises.
Enrolment refuses a board whose full reply would take longer than the worker's time limit,
unless you pass `--accept-slow`.

Joining by hand:

A Zero W can also serve inference to your main Grove as an enrolled worker, using the
native decoder (no Docker, no Ollama). Run `python3 cluster_setup.py` in this folder and
follow the prompts. Details and limits: [docs/CLUSTER.md](CLUSTER.md#raspberry-pi-zero-w-workers-native-inference-only).

## Making it faster and more reliable

- `sh install-zero-w.sh --zram` adds compressed swap in RAM (zram-tools, lz4, half of RAM).
  It needs sudo, is off by default, and never uses the SD card. Check it with `swapon --show`.
- `python3 cluster_setup.py mode worker|local` switches the board between serving the cluster
  and running your own Grove. The two never run together.


- `sudo raspi-config` → **Advanced Options → Memory Split → 16 MB**. It frees
  ~48 MB of the 512 MB for Python and the model.
- `sudo apt install -y zram-tools` compresses swap in RAM; SD-card swap is the
  usual cause of stalls and card wear.
- Use **Raspberry Pi OS Lite** and stop what you do not need
  (`systemctl disable --now bluetooth hciuart` if you have no Bluetooth use).
- Pick the smallest model that answers well: **Nano** is fastest, **Micro** is
  a good default, **Lite-Q4** is the largest sensible choice here.
- Leave `GROVE_MODEL_IDLE_SECONDS=60`. Reloading is cheap because the model is
  `mmap`ed, and dropping it returns RAM to the system.
- Do **not** overclock: the Zero W has no heatsink and marginal power delivery.

### Why long answers used to crawl

Every model has a fixed context window (Nano 64 tokens, Micro 128, Lite and
Lite-Q4 256). Past that point the decoder used to renumber the retained
positions and re-encode the whole window for **each** new token, so the cost
per token grew with the window instead of staying flat. The decoder now keeps
absolute positions in a ring: RoPE attention only depends on the offset
between two positions, so the same attention comes out of O(1) work per token.
`GROVE_ROLLING=0` brings the old path back.

Measured on an x86-64 test host (one pinned core, `g++ -O3`), cost per generated
token once the window is full:

| model | window | before | after | speed-up |
| --- | --- | --- | --- | --- |
| Nano | 64 | 0.065 ms | 0.009 ms | 7× |
| Facts | 96 | 0.172 ms | 0.015 ms | 12× |
| Pocket | 96 | 0.725 ms | 0.036 ms | 20× |
| Micro | 128 | 2.051 ms | 0.040 ms | 51× |
| Reader | 96 | 3.165 ms | 0.058 ms | 55× |
| Lite | 256 | 35.3 ms | 0.242 ms | 146× |
| Lite-Q4 | 256 | 86.8 ms | 0.388 ms | 224× |

**These are host numbers, not board numbers.** Earlier work here estimated an
ARM1176 at roughly 10–40× slower per token than this host for the same work —
an estimate, never measured — so treat the table as relative improvement only. The other two changes in the same commit are small
and apply everywhere: INT4 weights (Lite-Q4 only) are decoded to bytes once at
load instead of on every multiply (**31 %** fewer µs/token), and the RoPE
frequency table is built once per model instead of once per token (**+1–4 %**
on the dense models). Dense per-token cost is otherwise unchanged, because it
is dominated by the int8 matrix-vector products in `native.cpp`.

What stays bit-identical: everything up to the window, for all 21 models
(63/63 byte-identical outputs). What can change: text generated **past** the
window, because the window arithmetic is now done in a different order. Both
variants decode the same 256 tokens with the same attention; they occasionally
pick a different continuation at a near-tie. With `GROVE_ROLLING=0` the output
is byte-identical to the previous decoder even past the window (verified at
300 tokens on all 21 models).

### Measuring instead of guessing

Token rates depend heavily on the SD card, the model and the prompt, so
measure on your own board rather than trusting a table:

```sh
time ./grove models/Grove-Nano-v0.4.grove 'hello' 20
time ./grove models/Grove-Lite-Q4-v0.4.grove 'hello' 20
```

The status panel reports per-request milliseconds, free memory, load average
and SoC temperature, so you can see the first request (loads the model) versus
later ones (already resident).

## Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| `Illegal instruction` | the decoder was built for another architecture; delete `grove`, re-run `install-zero-w.sh` on the Pi |
| `install-zero-w: no Pi Zero W detected` | wrong board or a 64-bit Image; check `cat /proc/device-tree/model`, use `--force` only for testing |
| `Cannot map model` / `Truncated model` | copy finished: re-copy the `.grove` file and check `sha256sum` |
| Dashboard unreachable over the network | you did not pass `--lan`, or your router gives a name the Pi does not know; use the IP shown by `hostname -I` |
| `403 Invalid host` | the name you used is not in `GROVE_ALLOWED_HOSTS`; add it, e.g. `grove.lan:8080`, and restart |
| Service restarts in a loop | `journalctl --user -u grove -n 50`; the first start also builds `grove-data/` and `assistant.db` |
| Answers get truncated or the model repeats | press **Release model** in the status panel, then ask a shorter question |
| `sorry, unimplemented: Thumb-1 'hard-float' VFP ABI` | you are compiling by hand without `-marm`; the installer already passes it |
| Board reboots under load | power supply and cable: the Zero W needs a solid 5 V at 1 A |

## How this was verified

The board itself was not available, so the parts that a board would exercise
were checked directly:

- **32-bit behaviour.** The decoder was built as a real 32-bit x86 ELF and run
  against all 21 models in this repository with four prompts each: 84/84
  outputs byte-identical to the 64-bit build, and nine corrupt or truncated
  inputs produced the same exit codes and error text. This is the class of bug
  the 64-bit dimension checks exist for.
- **The ARMv6 target.** Cross-built in CI with the installer's own flags
  (`-march=armv6 -mfpu=vfp -mfloat-abi=hard -marm`). The objects compiled from
  `grove.cpp`/`native.cpp` carry `Tag_CPU_arch: v6` and `Tag_FP_arch: VFPv2`
  — an ARM1176JZF-S — and the linked binary is ELF32, EABI5, hard-float. (The
  linked binary's own `Tag_CPU_arch` is not checked: linking against a build
  host's armv7 libc merges it upward, which is why CI asserts on the objects.
  Raspberry Pi OS ships armv6 libraries, so the board's link stays v6.)
  It is not executed: CI has no AArch32 support and there is no board here, so
  speed and float-edge behaviour remain unmeasured.
  That check earned its keep immediately: without `-marm`, Debian/Ubuntu armhf
  `g++` defaults to `-mthumb`, and Thumb-1 cannot carry the hard-float VFP ABI,
  so the board build failed with `sorry, unimplemented: Thumb-1 'hard-float'
  VFP ABI`. If you build by hand, keep `-marm`.
- **The speed-up above.** Measured on a x86-64 host with a pinned core, not on
  a board: the per-token cost past the window, old decoder versus new, plus
  output parity — 63/63 byte-identical outputs before the window, 63/63
  byte-identical at 300 tokens with `GROVE_ROLLING=0`, and the new default
  reproduces the previously opt-in `GROVE_ROLLING=1` path exactly (21/21).
  The 32-bit check in `tests/test_pi_zero.py` skips its `-m32` half when the
  host has no gcc-multilib (this one does not), so the 32-bit half of the
  earlier verification was not re-run for this commit. Nothing in the change
  is width-dependent — the new INT4 expansion reuses the existing
  `uint64_t(i)*o` overflow check and only adds one `int8_t` per weight.
- **Delivery.** Both paths were run end to end: a fresh `git clone`, and a
  release archive (`--with-models` and without) extracted onto a host with no
  checkout. Installer, `settings.json`, smoke test, dashboard, chat, uploads
  and the systemd unit (`systemd-analyze verify`, plus its exact `ExecStart`
  and `Environment` under a systemd-like minimal environment) were exercised.

## Uninstall

```sh
systemctl --user disable --now grove.service
rm -f ~/.config/systemd/user/grove.service
rm -rf grove-data assistant.db    # conversations and settings
```

The code, the `grove` binary and `models/` stay wherever you cloned them.

## Coordinator relay fallback (optional)

A standalone Zero W dashboard with no chat model can forward plain
questions to the coordinator (for example a Pi 5), which answers with
its own models:

1. On the coordinator, enroll the Zero W as a worker (see
   [CLUSTER.md](CLUSTER.md)); its token lands in
   `~/.config/grove/cluster.env` there.
2. On the Zero W dashboard, under **App settings → environment**, set
   `GROVE_COORDINATOR_URL=http://<coordinator>:8080` and
   `GROVE_WORKER_TOKEN` to that same token (or `GROVE_RELAY_TOKEN`).
   Restart the dashboard service.
3. Leave the chat model on **Auto** or **Local tools** with no small
   `.grove` chat model installed.

Behaviour: local deterministic tools still answer first; plain chat
questions with no local model are relayed and labelled
`Coordinator relay`. Slash commands are never relayed. The coordinator
endpoint (`POST /worker-relay`) requires a registered worker's token,
accepts plain questions only, and records the exchange in its own
history under a `worker-relay:<id>` session. If the coordinator is
unreachable, the Zero W simply shows its usual "select a model"
guidance.
