# Future options

Candidate integrations and ideas that have been evaluated and
deliberately parked. Each entry records why it is parked and what
would make it worth revisiting, so the evaluation does not have to
be repeated from scratch.

### Licensing rule for candidate repositories

- Candidates are screened on technical merit first. A missing licence is not a reason to reject a repository.
- **Documented licence** (for example MIT, BSD or Apache-2.0): code may be copied or adapted only when the copyright and licence notice are kept, any NOTICE file is kept, the changes are marked, and the source is credited. Grove's own licence does not change these terms.
- **No licence:** the code is still the author's copyrighted work, because copyright exists from creation and does not depend on registration. Grove uses the approach only: it reimplements the idea from the description and does not copy the code or text. Code is copied only with the author's written permission, recorded in the repository.

## ICM repositories (audited and adopted 2027-01-01, against Grove 1.8.4)

The four RinDig repositories were evaluated together and **implemented**, not
parked: [Interpretable-Context-Methodology](https://github.com/RinDig/Interpretable-Context-Methodology),
[icm-architect](https://github.com/RinDig/icm-architect),
[cost-of-remembering](https://github.com/RinDig/cost-of-remembering) and
[agentless](https://github.com/RinDig/agentless) (all MIT). The complete audit,
including the LongMemEval numbers, statistical caveats, license/trademark
notes and what did *not* transfer, is in [ICM_AUDIT.md](ICM_AUDIT.md).

What was adopted: layered plain-markdown context loading under an explicit
budget, deterministic per-session filing and retrieval with token accounting,
a dashboard edit surface, a cold walk test and link validator, numbered stage
workspaces with fresh-context checks, and a read-only restructure planner.
What was rejected: `CLAUDE.md`/`AGENTS.md` auto-discovery, API-priced
LLM-built memory ($2.46 per memory with Sonnet 5), a shell write verb, and
`viz.py`'s jsDelivr dependency. See [ICM_MEMORY.md](ICM_MEMORY.md).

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

## Raspberry-Pi-5-Mobile-LLM (Dubstop26789, evaluated 2027-01-01)

Skeleton project (a `llama_infer.sh`, a macOS clipboard
watcher, PowerShell env config): a Pi 5 plugged into a computer
that watches the clipboard and generates or summarizes text.
No implementation beyond stubs.

Only the concept is borrowable: a clipboard-triggered local
summarize/generate skill. Grove's dashboard clipboard use is
copy-outbound only (the worker-command copy button). Any such
feature would need explicit per-item opt-in — clipboard
contents routinely include passwords and tokens, so a silent
watcher would be a security regression.

Verdict: concept noted, nothing to adopt.

## pi-llm-eval (monaj07, evaluated 2027-01-01)

Public benchmark site: 10 local LLMs on a Pi 5 (8 GB), 160
deterministic cases each, thinking off and on, reporting
accuracy, median seconds per case and peak memory. Findings
relevant to Grove's model tiers:

- Thinking mode is model-dependent, not a universal win:
  LFM3 32% -> 73% (but 8.7 s -> 3.2 min per case);
  gemma4:e2b 43% -> 69% (13.6 s -> 1.2 min); qwen3.5:4b
  41% -> 31% and 10 min per case — thinking hurt. Results are
  only comparable within one thinking mode.
- Peak memory surprises: gemma4:e2b peaks at 6.2 GB on an
  8 GB board. Nominal parameter class is not RAM class
  (multimodal and resident overheads). Grove's tight-tier
  `min_memory_bytes` profile floors should be sanity-checked
  against measured peak RSS, not file size alone.
- Fast-and-weak floor: LFM2.5-1.2B is fastest (5.1 s, 1.7 GB)
  but only 17%; LFM3 (thinking off) gives 32% at 8.7 s / 2.1 GB.

Use as external reference data for `chat_model_setup.py`
profile choices and for `reasoning_eval.py` case design
(deterministic case suite, median-of-runs timing, peak RSS).
No code to adopt (a results site); link:
https://monaj07.github.io/pi-llm-eval/models/

## edge-llm-autoinstall (luandro, evaluated 2027-01-01)

RAM-tiered installer for a 4 GB Pi 5: detects the board and
installs Qwen3.5 0.8B Q4_K_M by default (`safe`, context capped
at 4096 tokens) or 2B Q4_K_M with `--mode best` (2048 context);
at most two parallel compile jobs; one request at a time;
`--dry-run` supported. Documentation carefully separates
verified-on-device measurements from community-reported ones.
Planned STT/NMT/LLM voice pipeline under a strict rule for
4 GB boards: never keep all engines loaded — unload between
stages. Also tracks an LFM3-Hermes agent experiment with the
note to never misreport the physical context size to the
agent.

Relationship to Grove: convergent with the existing tight
tier (auto-engage on small ARM, GGUF/Ollama caps, idle unload)
and the Zero W installer's `--dry-run`. Borrowable details:

- Audit that advertised `context_tokens` in model profiles
  never exceeds what the RAM tier can hold including KV
  cache (Grove autotunes context; make the cap explicit).
- Evidence labels in user-facing model advice: verified on
  this hardware vs community-reported, kept distinct.
- Sequential-load scheduling (unload between stages) as the
  pattern for any future voice pipeline on small boards.

Verdict: no adoption needed; validates the current direction.
Two small documentation/audit actions noted above.

## LLM-ollama-webui-Raspberry-Pi5 (adijayainc, evaluated 2027-01-01)

Beginner tutorial from 2024-25: Docker Compose with Ollama
plus the legacy ollama-webui (Open WebUI predecessor) on a
Pi 5, TinyLlama via screenshots. Grove ships its own
dashboard and native installers with no Docker dependency.

Verdict: nothing borrowable; noted for completeness.

## pi5-home-llm (Aghabeiki, evaluated 2027-01-01)

Home Assistant app (MIT) with its own small C/AArch64-assembly
engine. Models: Gemma 4 E2B/E4B (vendor-measured 18-20 tok/s
short-chat for E2B on Pi 5 8 GB, 1.6 GB mapped RAM) and Ling 3.0
Tiny MoE with partial residency — hot experts stay in memory,
cold ones stream from the card, with a configurable MB budget
(the same principle as LAMQ expert streaming, which Grove
already supports). Google's LiteRT-LM engine is bundled
side-by-side as a comparison. OpenAI-style API with per-request
model selection by name and `GET /v1/models`; models download
only on click, with prepared-file sizes shown honestly
(download 3.4 GB becomes 5.0 GB on the card). Thinking is on
by default because tool use collapses without it (E2B:
43/48 home jobs with thinking vs 12/48 without). The engine
learns a next-token shortlist from a sample text instead of
scoring all 262,144 vocabulary entries, and grammar-forced
home commands scored 15/15.

Borrowable:

- **Prepared-size honesty in model setup:** show the final
  on-disk footprint (download + prepared/cache), not just the
  download size. Grove's `chat_model_setup.py` disk advice
  could include this.
- **Home Assistant integration:** Grove has none. Exposing
  Grove as an HA Assist/tools endpoint is a possible future
  application (their Assist control path is explicitly
  untested — concept only).
- Same-model second-engine comparison as an acceptance-test
  pattern for any future backend (cf. the pi-infer and
  openset-llm entries above).

Verdict: watch. Gemma 4 E2B's speed/RAM numbers make it a
candidate future compact profile if Grove adds Gemma 4 GGUF
options — validate on-device first; several of their Pi
measurements are explicitly unmeasured or emulator-only.

## Second GitHub survey: candidate ideas (recorded 2027-01-01, against Grove 1.10.0)

These are ideas, not repositories to adopt. Each one names the Grove
workflow it would touch. Nothing in this section is implemented.

### Retrieval evaluation harness for pack lookup

Idea: a golden set of questions, each with an expected source and
subject, scored by hit rate, MRR and nDCG against
`packs08.evidence()`. It is a stdlib test with no LLM, so it can gate
CI. The pattern comes from `orrevua/simple-local-ragkit`, whose
evaluation is source-anchored and deterministic (no licence declared;
last pushed 2026-10-22).

Why it is not built yet: no retrieval in Grove has any measurement.
This is the prerequisite for the embedding idea below.

Revisit when: before any change to `knowledge.search()` or to
`packs08.lookup()` ranking.

If adopted: `tests/test_pack_retrieval.py` with a golden JSON file
under `tests/fixtures/`, built from a seeded fixture database rather
than the owner's data.

### Structured output from Ollama (`format` JSON schema)

Idea: send a JSON schema in Ollama's `format` field for any Grove call
that expects model-produced JSON. Ollama documents this in its
[structured outputs guide](https://docs.ollama.com/capabilities/structured-outputs),
and the feature arrived in v0.5 ([release notes](https://newreleases.io/project/github/ollama/ollama/release/v0.5.0)).

Grove's Ollama chat payload in `ollama88.py` (around lines 103 to 117)
sets `options`, `keep_alive` and `num_predict`, but never `format`.
Only `assistant.py` calls the model directly today. A schema enforces
shape, not content, so the output must still be validated.

Why it is not built yet: few call sites parse model JSON. It overlaps
the parked TinyBrain GBNF idea, and Grove pins no minimum Ollama
version to check against.

Revisit when: a feature needs model-produced JSON (tool-call planning
or structured extraction), or a failure is traced to malformed JSON.

If adopted: add `format` only behind an explicit argument, check the
Ollama version at startup, and keep the existing repair path.

### Hybrid embedding retrieval (sqlite-vec with nomic-embed-text)

Idea: replace the random-indexing leg in `semantic.rank()` with
`nomic-embed-text` vectors stored in sqlite-vec (`vec0`). Keep the FTS5
leg and the rank fusion that `knowledge.search()` already does. Keep
random indexing as the offline fallback. The gain is the semantic leg
only; the fusion already exists.

Sources: [sqlite-vec](https://github.com/asg017/sqlite-vec) (Apache-2.0,
last pushed 2026-05-18; the README says it is pre-v1 and may change
incompatibly). [ProjectRecall](https://github.com/mishazim/ProjectRecall)
and [sqlite-rag-mcp](https://github.com/giuseppeferretti/sqlite-rag-mcp)
show hybrid RRF patterns, but their metrics are self-reported.

Why it is not built yet: there are no retrieval measurements (see the
harness above). sqlite-vec is a native extension, which the ICM code's
stdlib-only rule rules out for that package. Zero W has 512 MB of RAM
and cannot run an embedding model beside a chat model.

Revisit when: the harness exists and shows that the random-index leg
misses paraphrased questions the packs are asked.

If adopted: Pi 5 and desktop only, gated by `model_profile()`. The
index records its embedding model and dimension, and vectors from two
models never share a table.

### Placement preview for cluster jobs

Idea: before a cluster job loads a model, show the memory each worker
would need, as a dry run. exo exposes `GET /instance/previews`, which
lists valid placements with a memory delta per node (see the
[exo write-up](https://dev.to/private_localai/exo-splitting-one-model-across-several-machines-and-the-rules-it-sets-for-joining-5g4e)).
Grove's only dry run is `switch_mode(dry_run=True)` in
`cluster_setup.py`, which prints systemd steps and says nothing about
placement.

Why it is not built yet: exo itself does not run here (MLX on Apple
silicon, Linux CPU only). The idea needs the memory figures each
worker reports, and I have not confirmed that those exist.

Revisit when: a cluster user hits an out-of-memory failure after a
model loads, or a second worker class is added.

If adopted: a read-only `cluster preview <model>` action in the
dashboard, built on the worker memory figures once confirmed.

### Read-only root overlay for Pi appliances

Idea: an optional overlay root, so SD-card writes stop, with all
owner data on a separate partition. Sources:
[chesty/overlayroot](https://github.com/chesty/overlayroot) (last
meaningful change 2022),
[marklister/overlayRoot](https://github.com/marklister/overlayRoot)
(2019), and
[chrisramsay/pi-overlay-toolkit](https://github.com/chrisramsay/pi-overlay-toolkit)
(no licence declared; last pushed 2026-11-21), which warns that every
change vanishes at reboot unless the overlay is switched off.

Why it is not built yet: Grove writes its databases, ICM files and
logs to the same disk. Without a separate data partition, a reboot
discards them. `docs/LOW_POWER.md` already covers SD wear.

Revisit when: a Pi appliance is deployed unattended, or an SD card
fails.

If adopted: document the partition layout first, add an overlay
status check to `diagnostics.py`, and copy code from the reference
repository only as the licensing rule above allows.

### Read-only offline MCP server for packs

Idea: a stdio MCP server that exposes `packs08.lookup()` and
`evidence()` as read-only tools, with the catalog as resources. No
network, no writes, and errors returned as tool results with
`isError: true`. The pattern comes from
[constructelligence-lab/construction-mcp](https://github.com/constructelligence-lab/construction-mcp)
(MIT; last pushed 2027-01-01).

Grove has an MCP client (`rea_mcp.py`) and no MCP server.

Why it is not built yet: it exposes owner data to an agent outside
Grove. The use is a coding agent on the same machine, which Grove does
not target today.

Revisit when: the owner asks to query packs from Claude Code or Codex
on the same machine.

If adopted: stdio only and read-only, with no tool that writes memory.
Test the handshake against the protocol versions the reference server
accepts.

### whisper.cpp as a second speech engine

Idea: a second speech-to-text engine beside Vosk, chosen by config, for
`assistant.listen()` (which calls `listen(cfg['vosk'], 5)`).
[whisper.cpp](https://github.com/ggml-org/whisper.cpp) is MIT licensed
(last pushed 2026-12-11) and documents Raspberry Pi support.

Claims: one [comparison](https://www.promptquorum.com/power-local-llm/local-whisper-stt-comparison)
reports that tiny and base run at or above real time on a Pi 5. It
says those figures are community-reported, not measured. In the same
comparison, Vosk uses less RAM.

Why it is not built yet: there is no same-clip measurement on Grove's
hardware, and Vosk works. This is a Pi 5 option only, not Zero W.

Revisit when: voice commands misrecognise often enough to matter, and
a Pi 5 measurement exists.

If adopted: use the second-engine acceptance pattern from the
openset-llm entry. Run the same clip through both engines and record
word error rate and latency. Keep Vosk as the default.

### Rejected in the second survey

- **exo:** MLX on Apple silicon; Linux runs CPU only.
- **llama.cpp RPC, kluster-llm, AMD cluster playbooks:** `rpc-server`
  has no authentication, and the upstream README says not to run it on
  an open network.
- **local-mcp-server:** homelab control with SSH keys, Proxmox and
  write tools.
- **ai-dev-toolkit-mcp:** unrelated tools, plus a hosted endpoint on a
  third-party domain.
- **my-localmcp:** code context, which is not a Grove workflow, and it
  overlaps the embedding idea.
- **github-mcp-server:** built for coding agents. Grove uses `gh`
  directly.
- **construction-mcp:** domain data. Only its MCP pattern is borrowed,
  as described above.

## Third GitHub survey: candidate ideas (recorded 2027-01-01, against Grove 1.10.0)

Again these are ideas, not adopted repositories. Nothing here is
implemented. Licence and last-push dates were read from the GitHub API
on 2027-01-01.

### Header-only GGUF memory estimate

Status: built on `arena/14e31a63-ai-model` (`gguf_header.py`, used by
`low_power.gguf_memory_error()`). The estimate is not yet calibrated on a
Pi 5, so it gates only the tight tier, as the size check did. See
`docs/ARCHITECTURE.md`, "GGUF header estimate and bounded reads".

Idea: read the fixed GGUF header fields (block count, context length,
KV head counts, key and value lengths) with a stdlib parser, and
estimate KV-cache and resident memory before a load. Grove does not
read the header today. `low_power.gguf_memory_error()` compares file
size with free RAM, and `gguf_worker.DEFAULT_MEMORY_MIB` is a fixed
2048 MiB cap (the Pi 5 tier derives its cap from free RAM instead).

Sources: [gguf-header-estimator](https://github.com/venumadhav0583/gguf-header-estimator)
(MIT; pushed 2026-10-25; 0 stars). It is a single-author paper artifact.
It reads the header in one 4 KB range, and its coefficients were
calibrated on a 2 vCPU, 8 GB host, so they must be refitted for
Grove's backend. [gpustack/gguf-parser-go](https://github.com/gpustack/gguf-parser-go)
(MIT; pushed 2026-12-26) is a Go estimator. Use it only as a reference
for the estimation logic.

If adopted (now built): a bounded stdlib parser, with every count,
string and array checked against the file size and a cap before it is
read, and an estimate that refuses a load only on the tight tier. The
upstream Ollama reports show what happens without those bounds (see
the Ollama entry below). Still open: calibrate the coefficients on the
Pi 5 against measured resident memory.

Revisit when: a GGUF is refused on the Pi 5 when it would have fit, or
a load swaps despite passing the size check.

If adopted: a stdlib `gguf_header.py` with fixed caps on key count,
string length and array length, checked before allocation. Test it
against hand-built headers. Feed the estimate into
`gguf_memory_error()` only on the tight tier, and keep the size check
as the fallback.

### Build provenance for release artifacts

Status: built on `arena/14e31a63-ai-model`. The build job attests the installer
files with `actions/attest@v4`, and the publish job verifies them with
`gh attestation verify` before any release asset is uploaded. The owner chose
this on 2027-01-01. See `docs/ARCHITECTURE.md`, "Build provenance for installers".
The trusted identity is this repository's `build-installers.yml` workflow.

Original idea: sign build provenance for the installers with
[actions/attest](https://github.com/actions/attest) (MIT; v4 is the
current recommendation). Grove's repository is public, so artifact
attestations are available on every GitHub plan. The build job
(`.github/workflows/build-installers.yml`) currently has only
`contents: read`. It would need `id-token: write` and
`attestations: write`, set at job level. The publish job
(`publish-installers.yml`) would then run `gh attestation verify`
before it marks a release public.

The release workflow already writes SHA-256 files, but nothing in the
repository signs or attests them. Those checksums show that the file
was not corrupted in transit. They do not show where it was built.

Decision: built. The owner chose the identity (this repository's build
workflow). The check runs on a dispatched build from the branch, not on a
tag, because publish runs only from `main`.

### Prometheus-style metrics endpoint

Status: built on `arena/14e31a63-ai-model` (`metrics_export.py`, `GET /metrics`
in `dashboard.py`). It exports RAM, load, temperature, residency, process
memory, ask counters and the configured cluster worker count. Tokens per
second and model load time are not exported, because Grove does not record
them at runtime. See `docs/ARCHITECTURE.md`, "Prometheus metrics endpoint".

Idea: a read-only `/metrics` route in the dashboard, in the Prometheus
text exposition format. The format is line oriented, with `# HELP` and
`# TYPE` lines, and label values escape backslash, quote and newline.
Candidate metrics: model load time, tokens per second, available RAM,
temperature, and cluster worker count. Grove has no `/metrics` route;
a search for `/metrics`, `prometheus` and `openmetrics` in the
repository returns nothing.

Sources: the format is specified in the
[Prometheus exposition format docs](https://prometheus.io/docs/instrumenting/exposition_formats/).
[prometheus/client_python](https://github.com/prometheus/client_python)
(Apache-2.0; pushed 2026-12-30) is the reference client, but it is a
dependency. Grove's stdlib rule favours writing the handful of lines by
hand.

Why it was not built earlier: no operator had asked to scrape the Pi, and
the dashboard's existing numbers needed checking before export. The check
found that tokens per second and model load time are not recorded at runtime,
so they are left out rather than invented.

Revisit when: the owner runs Grove on a monitored fleet, or wants to
graph cluster health.

If adopted: a stdlib writer in the dashboard. Put the route behind the
same `authorized()` check that gates the dashboard's other GET routes
(`dashboard.py`, around line 379). Never export prompts, file names or
model contents.

### Hands-free wake word

Status: built on `arena/14e31a63-ai-model` (`wake_word.py`, opt-in, Pi 5 and
desktop only). The owner chose this scope on 2027-01-01. Grove ships no model.
The owner downloads a model, accepts its licence in `settings.json`, and gets a
visible listening indicator with an off switch. See `docs/WAKE_WORD.md` and
`docs/ARCHITECTURE.md`, "Optional hands-free wake word".

Idea: wake-word detection before `assistant.listen()` (which captured a fixed
5 seconds) using [openWakeWord](https://github.com/dscripka/openWakeWord).
The code is Apache-2.0 (3,053 stars; pushed 2025-12-30). Its README says a
single Raspberry Pi 3 core can run 15 to 20 models in real time. That is a
self-reported figure, and the Pi 5 has not been measured here.

Licence: the pre-trained models are CC BY-NC-SA 4.0 (non-commercial,
share-alike), so they are not bundled. The embedding model is listed as
Apache-2.0 in the README. The training pipeline in the Apache-licensed code is
the other route, but the licence of a model trained that way has not been
checked.

What was not verified: accuracy on real speech and rooms. The tests use
synthetic ONNX fixtures, which check the call path only. The feature models
(`melspectrogram.onnx`, `embedding_model.onnx`) could not be downloaded in the
development environment, so the real-model path has not been run there.

If revisited: a real-audio evaluation with a recorded corpus, and a measured
Pi 5 latency.

### Ollama API exposure and a minimum version

Status: built on `arena/14e31a63-ai-model` (`ollama_exposure.py`, doctor
advice, `docs/ARCHITECTURE.md`, Ollama endpoint exposure). The minimum
version is the floor 0.31.2 from PR 17062, not a full fix.

Idea: document a minimum Ollama version, keep Ollama on localhost by
default, and add a diagnostics check for both. Upstream issue
[ollama/ollama#16189](https://github.com/ollama/ollama/issues/16189)
(still open when checked on 2027-01-01) reports that an unauthenticated
client can crash Ollama or exhaust its memory by uploading a crafted
GGUF through `/api/blobs` and `/api/create`. The report says it was
found on Ollama 0.24.0. Upstream PR
[ollama/ollama#17062](https://github.com/ollama/ollama/pull/17062),
"harden GGUF create flows", merged 2026-07-06. I did not verify
whether it covers every case in the issue. The latest release checked
is v0.40.26 (2026-12-24).

Grove's own code calls only `/api/pull` (`chat_model_setup.py`). It
never calls `/api/create` or `/api/blobs`. The exposure is therefore
indirect: any client that can reach the Ollama port can reach those
endpoints. That depends on the host the owner configures.

Why it is not built yet: Grove pins no Ollama version, and the
diagnostics do not check the listen address.

Revisit when: the owner exposes Ollama beyond localhost, or a release
is published that names these endpoints.

If adopted: a minimum version in the docs, a diagnostics warning when
the configured Ollama host is not loopback, and no use of crafted
GGUF files. Do not run the public proof-of-concept scripts. One of
them has no licence.

### Rejected in the third survey

- **pygguf:** its maintainer says it is no longer maintained and points
  to the official `gguf` package.
- **gguf-parser-go, as code:** Go, so it is a reference only.
- **rhasspy/wyoming-openwakeword:** a Wyoming server for the Home
  Assistant voice path, which is already parked.
- **openWakeWord-cpp:** last pushed 2024-07.
- **hirox/gguf-parser:** last pushed 2024-05.
- **pesti-gguf:** AGPL-3.0 Rust, not Python.
- **lumen-phone-agent and ShamanAgent:** Android and desktop vision
  agents, with no licence declared.
- **diy-alexa:** no licence, and it depends on a cloud model, so it is
  not offline.
- **ollama-security-research:** no licence, and it ships exploit
  scripts. Its findings are used above only through the upstream issue.
