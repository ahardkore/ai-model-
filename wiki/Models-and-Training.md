# Models and Training

Grove works with three kinds of models. They differ in size, where they
run, and what they are good at.

| Kind | Where it runs | Character |
| --- | --- | --- |
| Native (`.grove` files in `models/`) | The machine serving it | Tiny, fast, trained by Grove itself; the only kind a Pi Zero W can run |
| Ollama (GGUF) | The machine with Ollama installed | Large chat/coding models, downloaded once |
| LAMQ (`lamq:<model>`) | A `lamq serve` process (Apple Silicon or NVIDIA) | Trellis-quantized models with disk-streamed experts; RAM-capped presets, or a whole other machine |
| Cluster tags (`cluster:<tag>`) | An enrolled worker | Whatever that worker advertises; see [Workers and Clusters](Workers-and-Clusters.md) |

Models are discovered at startup: a file `models/finch.grove` becomes a
**Native · finch** chat option. Switching native models releases the
previous one, and idle models are released after a timeout on modest
hardware so memory stays available for other work.

## Chat models via Ollama

Install Ollama from [ollama.com/download](https://ollama.com/download)
(or use the Windows installer bundle, which includes a small GGUF chat
model and its runtime so chat works with no Ollama at all). Leave Ollama
running, then use **Install a chat model** in the dashboard: Grove
downloads the model, registers it only after Ollama reports success,
and selects it. Cancellation can leave partial files; interrupted
runtime downloads are cleaned up on the next attempt, while Ollama may
retain partial model data.

Stock options you may see, with their terms (each model keeps its
publisher's license):

- **Qwen2.5 (instruction variants)** — the 3B tag is under the Qwen
  Research License; the other sizes are Apache 2.0. Instruction-tuned
  models carry safety training and can refuse even benign requests.
- **Dolphin 3.0 8B** — owner-steerable (Llama 3.1 Community License);
  not weight-level modified and can still refuse.
- **Qwen2.5-Coder / Qwen3-Coder "abliterated" variants** — third-party
  builds advertised as reducing refusals (Apache 2.0). That is not a
  guarantee of zero refusals, safe output, or coding quality. The
  Qwen2.5-Coder line includes small 0.5B / 1.5B / 3B builds (~0.4 / 1.1 /
  1.9 GB) for memory-tight boards; only the 3B and larger are admitted
  for autonomous coding (the 3B's tight-tier floor is 2,560 MiB — see
  the low-power docs).

Grove applies its own policy separately; a model's refusal or approval
never overrides the operator's controls. For autonomous coding, either
set `improvement.json`'s `model` (or `routing_models`) explicitly to an
installed name — an explicit plan choice always wins — or install a
Grove-known autonomy-capable coder and let an unnamed plan resolve the
smallest installed one that fits measured free RAM. Custom/unknown
models still require explicit naming, and cluster plans never fall back
to a local model.

## Chat models via LookAtMyQuant (LAMQ)

[LookAtMyQuant](https://github.com/ShinMegamiBoson/lookatmyquant) is a
quantization compiler/runtime (`lamq serve`) for Apple Silicon (MLX) and
NVIDIA GPUs (CUDA). Its server speaks the OpenAI chat API, and Grove can
use it wherever it can use Ollama — chat, writing drafts, code drafting,
research assessment and autonomy — by naming the model `lamq:<model>`:

```jsonc
// settings.json — model id served by a local lamq serve on :8080
"models": {
  "LAMQ Gemma (streaming)": "lamq:Gemma-4-26B-A4B-LookAtMyQuant-7.0GB",
  // …or a LAMQ server on another machine (model after the port):
  "LAMQ worker": "lamq:http://192.168.1.20:8080/Qwen4-35B-A3B-LookAtMyQuant-11.8GB"
}
```

Start the server on the Apple Silicon or NVIDIA machine (Grove never
downloads LAMQ models for you; `lamq download` / Hugging Face does):

```sh
pip install lookatmyquant            # or lookatmyquant[cuda] on NVIDIA
lamq serve shinmegamiboson/Gemma-4-26B-A4B-LookAtMyQuant-7.0GB --preset auto --port 8080
# LAN worker: add --host 0.0.0.0 with LAMQ_API_KEY set on the server, and
# GROVE_LAMQ_API_KEY=<same key> where Grove runs.
```

Why this removes the RAM blockage that even small Ollama models hit:

- **Only active experts are resident.** The published MoE builds keep hot
  experts in a capped pool and stream cold experts, the token embedding
  table and similar lookup tables directly from SSD (0 MB RAM for those
  tables), instead of holding the whole checkpoint plus KV cache in RAM.
- **Presets cap the footprint.** `--preset 4gb` / `8gb_mac` / `auto` run
  the 7.0 GB Gemma 4 build in roughly 4 GB of memory; the Qwen4 mobile
  splits peak at 3.5 GB while serving a 35B-A3B-class model.
- **The coordinator stays thin.** Grove buffers only the streamed reply
  (bounded at 4 MiB). Pointed at a worker, nothing model-sized ever
  enters the coordinator's RAM — a Pi coordinator plus a Mac/NVIDIA
  LAMQ worker is the intended shape. You can also enroll that machine as
  a Grove worker with `cluster_setup.py worker --backend lamq`, then use
  it as `cluster:<model>` with Grove's token-authenticated transport.

For now the dashboard's own registration shortcut is **NVIDIA-only**: on a
host where detection finds a Turing-or-newer (compute capability 7.5+)
NVIDIA GPU with enough VRAM for a build, the settings page shows a
**LAMQ model on an NVIDIA GPU** section (hidden otherwise, or with
`GROVE_LAMQ_CUDA=off`) and registering a model there is enough — Grove
never downloads LAMQ weights or starts `lamq serve` for you; the
registration result prints the exact `lamq serve ... --device cuda`
command to run. The `lamq:` settings form and `--backend lamq` workers
work with any reachable `lamq serve`, including Apple Silicon hosts.

Caveats: the LAMQ runtime itself needs Apple Silicon or an NVIDIA GPU
(Turing/sm_75 or newer) — it does not run on a Pi or generic CPU, so a
Pi-only setup keeps its native models and simply gains nothing locally.
The served id is the checkpoint basename unless the server is started
with `--model-id`; a bare `lamq:` (or a server URL with no model part)
uses the single model the server reports. Thinking models return
reasoning separately; Grove answers from the final content, and if a
small token budget is spent entirely thinking, Grove says so — raise
the budget or lower the server's reasoning effort. `GROVE_LAMQ_URL`,
`GROVE_LAMQ_HOST`/`GROVE_LAMQ_PORT`, `GROVE_LAMQ_TIMEOUT` and
`GROVE_LAMQ_REASONING_EFFORT` override the default endpoint locally.

## Fitting models to machines

Profiles keep models and machines compatible:

- Oversized models are refused **before** dispatch when their published
  memory minimum exceeds what the machine has.
- Startup tuning caps context sizes to fit the host (for example, large
  Ollama contexts are reduced on boards without an AI accelerator).
- The Pi Zero W profile refuses GGUF, Ollama, NumPy and large weights
  outright — it serves small native models only. See
  [Low-Power and Hardware](Low-Power-and-Hardware.md).

## Training tiny native models

Grove can train small text generators and intent models on-device —
that is how its bundled `.grove` models were made, and the dashboard's
**Model studio** exposes the same pipeline (train, evaluate, continue
training). Available training options include `--qk-norm`, `--relu2`,
`--embed-norm` and `--scaled-init`, following the model and
initialization choices in [nanochat](https://github.com/karpathy/nanochat)
(MIT). Larger modern options (rotary embeddings, grouped-query
attention) are documented in the repository
([REASONING_SKILLS.md](../docs/REASONING_SKILLS.md) covers the advisory
skills built on top).

Notes for training at home:

- Training belongs on machines with spare capacity. Low-power profiles
  switch background training off entirely; a Zero W never trains.
- Native models are literal and corpus-bound: they echo the style of
  their training text. That makes them fast, private and predictable —
  and wrong in their own way when a question leaves the corpus. Retrieval
  (packs/documents) is what grounds their answers; see
  [Understanding AI](Understanding-AI.md).
- Measure before and after on the target device
  (`python benchmark_native.py models/<name>.grove "Hello"`).

For model advice from Grove's own memory, ask `/coach models`. For
fixed, reproducible probes use
`growth_benchmark.py --model "<name>"` — an opt-in probe, not a general
intelligence score.

## Which kind should serve what?

- Quick, offline, private answers on small boards → **native**.
- General chat and coding on a machine with RAM/GPU to spare → **Ollama**
  (locally or as a worker's advertised tag).
- Larger models than RAM comfortably allows, especially with a
  Mac/NVIDIA machine available as a worker → **LAMQ** (locally with a
  capped preset, by URL, or enrolled as a `--backend lamq` worker).
- Questions over your documents and the reference packs → either,
  because retrieval happens before generation either way.
