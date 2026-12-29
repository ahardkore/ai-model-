# Models and Training

Grove works with three kinds of models. They differ in size, where they
run, and what they are good at.

| Kind | Where it runs | Character |
| --- | --- | --- |
| Native (`.grove` files in `models/`) | The machine serving it | Tiny, fast, trained by Grove itself; the only kind a Pi Zero W can run |
| Ollama (GGUF) | The machine with Ollama installed | Large chat/coding models, downloaded once |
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
  guarantee of zero refusals, safe output, or coding quality.

Grove applies its own policy separately; a model's refusal or approval
never overrides the operator's controls. For autonomous coding, set
`improvement.json`'s `model` explicitly to an installed name — installing
a model does not enable autonomy.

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
- Questions over your documents and the reference packs → either,
  because retrieval happens before generation either way.
