# Future options

Candidate integrations and ideas that have been evaluated and
deliberately parked. Each entry records why it is parked and what
would make it worth revisiting, so the evaluation does not have to
be repeated from scratch.

## openset-llm (evaluated 2027-01-01, against Grove 1.8.2)

[opensetlabs/openset-llm](https://github.com/opensetlabs/openset-llm)
is a patch set on PrismML's llama.cpp fork with custom AVX-512/AVX2
kernels for PrismML's ternary Bonsai 2 models, speculative decoding
with the model's own multi-token-prediction head, fused attention,
multi-request batching (`--multi`) and prefix-resume for agent
loops. It serves an OpenAI-compatible API (`/v1`) with no
authentication. MIT licensed; version 0.3.8 at evaluation time.
Vendor benchmarks (8 vCPU / 8 GB, CPU only): 27B at 17-20 tok/s
with 83.1% coding pass@1, 9B at 41-44 tok/s in 2.5 GB; methodology
and reproduction scripts are published in its `bench/` directory.

### Why it is parked

- **No fast path on Grove's hardware.** The speed comes from
  x86-64 AVX-512 VNNI+VBMI kernels (AVX2 gets a slower 256-bit
  path). ARM64 is documented as an untested fallback using the
  fork's stock kernel, and Apple Silicon is unsupported by its
  installer. Grove's fleet is ARM64 (Pi 5) and ARM32 (Zero W), so
  the advantage does not transfer.
- **Model lock-in.** Only PrismML's Bonsai ternary weights run
  through its fast kernels (pinned fork). It would not speed up
  existing `.grove`, GGUF or Ollama models; it is a new model
  family, not a faster engine for current ones.
- **No server authentication.** Its docs say to keep it on
  `127.0.0.1` unless something in front adds auth, which fights
  Grove's token-based cluster enrolment if it were used as a LAN
  worker.
- **Young project.** Pre-1.0, single-vendor models, benchmarks
  self-reported (though reproducibly documented).

### Zero-code trial (x86-64 machines only)

Grove's LAMQ adapter (`lamq88.py`) is already a generic
OpenAI-compatible client: default endpoint `127.0.0.1:8080`, and
it sends an `Authorization` header only when
`GROVE_LAMQ_API_KEY`/`LAMQ_API_KEY` is set, which openset-llm does
not need. On an x86-64 Linux host (or Docker, or Windows via
WSL2), run openset-llm and point a Grove model at it, e.g.
`lamq:http://<host>:8080/openset-llm`. This pairing is untested;
a short smoke test would confirm it.

Windows/WSL2 notes from its install docs: raise WSL2 memory in
`%USERPROFILE%\.wslconfig` (`memory=10GB` on a 16 GB PC, then
`wsl --shutdown`); install into the Linux home directory, not
`/mnt/c`; most Intel 12th-gen-and-newer CPUs lack AVX-512 and get
the AVX2 kernels (~0.7x of the AVX-512 path), while AMD Zen 4/5
gets the full fast path. `./install.sh --check` reports which
path a CPU gets.

### Revisit when

- An ARM64 fast kernel path lands with published measurements, or
- an x86-64 machine joins the fleet as coordinator or worker, or
- the server gains authentication, and/or the project reaches 1.0
  with independent benchmark confirmation.

### If adopted later

Add a first-class `openset:` backend mirroring `lamq88.py`
(explicit owner opt-in, same size caps and streaming handling),
dashboard model entries, and a `cluster_setup.py` worker backend
option. Ideas worth borrowing independently of openset-llm
itself: prefix-resume for long agent loops (their traces re-read
~19k instead of ~96k prompt tokens) and multi-request batching
for a coordinator serving dashboard and workers concurrently.

## Multi-Modal-AI-Assistant-on-Raspberry-Pi-5 (Chappie02, evaluated 2027-01-01)

Offline Pi 5 appliance (MIT): Gemma 3 4B IQ4_XS via
llama-cpp-python, YOLOv8n object detection (ultralytics),
Vosk speech-to-text, espeak text-to-speech, sounddevice
push-to-talk, ChromaDB + all-MiniLM-L6-v2 retrieval memory
(top-3 chunks), and a physical interface — SSD1306 OLED with an
idle eye animation plus three GPIO buttons (push-to-talk,
detect, capture). No tests or CI; mostly uploaded files.

Overlap with Grove is large: Grove already has Vosk STT and
espeak-ng TTS (`devices.py`), camera capture via `rpicam-still`,
SQLite FTS5 lexical knowledge search (`knowledge.py`), a Kokoro
TTS experiment in the deliverables, and a documented Hailo AI
HAT path for accelerated vision (see `docs/PI5_AI_HAT.md`).

Borrowable, if ever wanted:

- A physical OLED + button interface. Grove is headless with a
  web dashboard only; this is the pattern for a desk-appliance
  presence (status eyes, push-to-talk button, no terminal).
- YOLOv8n as a detection tool ("what is in front of the
  camera"): ~6 MB model, 1-3 s per detection once loaded.
  Grove captures photos but has no detection skill; the Hailo
  path supersedes this only when the HAT is fitted.
- Explicit retrieval degradation: any RAG init/retrieval
  failure falls back to plain inference without interrupting
  the user, and conversation memory in the store is capped
  (rolling 100 entries).

Verdict: ideas only, low priority. Heavy dependencies
(ChromaDB/sentence-transformers) run against Grove's lean
stdlib-first payload; revisit only if a physical interface or
a detection skill is wanted.

## pi-infer (mfranzon, evaluated 2027-01-01)

From-scratch C++20 NEON inference engine for Raspberry Pi 5
clusters (MIT, very actively developed). Own `.pim` model
format (safetensors converted, mmap-able, byte-verified against
HF); tokenizer and chat formats checked token-identical
against HF; an f32 reference forward pass provides the yardstick
for quantized kernels (KL divergence, top-1 agreement,
perplexity). q4 `sdot` kernels; OpenAI-compatible server on
port 9990 with optional `--api-key`; `response_format`
JSON is enforced during sampling via a JSON grammar; a request
extending the previous conversation prefills only the new
tokens. Headline mode slices a MoE model across four Pi 5s on
gigabit Ethernet with expert placement searched on router-log
co-use: Qwen4-35B-A3B at 9.74 tok/s across four nodes
(~68 ms compute + ~34 ms sync per token). Single-node Pi 5:
LFM3-1.7B ~11.6 tok/s decode, Qwen3-4B 4.72 tok/s (vs
distributed-llama fork 9.6 / 3.44).

Not adoptable for the current fleet: cluster mode needs four
AArch64 Pi 5s; pi-infer is AArch64-only, so the 32-bit Zero W
cannot participate, and its `.pim` format is incompatible with
Grove's `.grove`/GGUF/Ollama models. Single-node it could be
reached through the same OpenAI-compatible adapter pattern as
LAMQ/openset-llm, but gains over Grove's existing GGUF paths
are unproven.

Borrowable methodology:

- A KL-vs-f32-reference quality gate for every quantization
  before it ships (`pim-quality`): Grove's model benchmarking
  could adopt reference-logit KL/top-1 agreement for quant
  selection decisions.
- Router-log co-use expert placement, if MoE experts are ever
  sharded across Grove workers.
- Sampling-time enforced JSON (see also TinyBrain GBNF below).

Verdict: park and watch, like openset-llm but much closer to
Grove's world; revisit if the fleet grows to multiple Pi 5s or
single-node benchmarks beat llama.cpp clearly on Grove's
candidate models.

## Pi5-LLM "TinyBrain" (Jiaming-Liuu, evaluated 2027-01-01)

Fully offline tool-using agent on one Pi 5 (MIT; Columbia
Embedded AI course project, May 2026). Qwen3.5-2B Q4_K_M on
llama.cpp (measured 7.11 tok/s, ~1 s TTFT, 2.7 GB peak on the
Pi 5). A GBNF grammar constrains the planner to emit exactly
one JSON tool call per step (`{"skill": ..., "args": {...}}`);
a sandboxed executor runs five skills (status incl. BME280/UPS
HAT sensors, list/read files, read PDF, write file); the same
model then streams a free-form reply with `<think>` blocks
stripped by a small state machine. Robustness mechanisms:
truncation-aware JSON repair, repeat-call detection (same
skill+args more than 3 times stops the loop), a 10-step cap,
and streamed-output loop detection. The sandbox has two
backends: local files on the Pi, or the user's PC folder via
the browser File System Access API proxied over an SSE bridge.
Benchmarks: HellaSwag/MMLU/TruthfulQA accuracy plus an
efficiency harness sampling RAM at 4 Hz and CPU temperature
before/after each prompt.

Most directly borrowable ideas for Grove's planner/autonomy
loops (currently prompt-instructed JSON, no decode-time
grammar found in the GGUF/autonomy paths):

- **Grammar-constrained tool-call emission** (GBNF via
  llama.cpp, or pi-infer-style sampling-time JSON grammar)
  removes malformed-JSON and hallucinated-tool-name failures
  by construction where the backend supports it.
- **Planner-view isolation:** the planner sees only the
  current turn's tool exchanges, not prior assistant replies —
  otherwise it reads "an answer already exists" and stops
  immediately. Cheap and subtle.
- **Repeat-call detection** on `(skill, args)` plus a hard
  step cap as an explicit anti-loop guard.
- Truncation-aware JSON repair and think-block stripping in
  streamed replies; sandbox path normalization that degrades
  gracefully (hallucinated absolute path resolves to its
  basename inside the sandbox).
- Benchmark methodology: per-prompt thermal/RAM sampling in
  the efficiency harness; Qwen3.5-2B Q4_K_M is also a data
  point for a future tight-tier chat model.

The browser-folder sandbox mode is genuinely novel but
Chrome/Edge-only with secure-context friction, and sits
outside Grove's confined-workspace model; treat as a longer
-term option. Model quality ceiling is visible (2B planner;
67-186 s per coding task in their evaluation).

Verdict: steal the planner-hardening ideas (grammar
enforcement, planner-view isolation, repeat detection) when
next touching the autonomy/planner paths; park the
browser-sandbox mode.
