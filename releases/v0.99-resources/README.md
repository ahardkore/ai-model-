# External AI/data repository review

Reviewed 2026-12-19. Repositories are discovery material; contents are not automatically vetted, licensed for redistribution, or suitable to train Grove. No external model, dataset, or code was downloaded or installed.

## Prior leads

| Repository | Relevance | Recommendation |
|---|---|---|
| [ParlAI](https://github.com/facebookresearch/ParlAI) | Shared interface to dialogue and QA tasks; MIT code, archived July 30, 2026. | Wizard of Wikipedia could test evidence-grounded dialogue. Its loader points to an archive hosted at `parl.ai`, inaccessible here; no substitute mirror used. Task data terms vary. |
| [PolyAI conversational-datasets](https://github.com/PolyAI-LDN/conversational-datasets) | Reproducible response-selection formats; very large Reddit, OpenSubtitles, Amazon QA. | Not a direct factual-QA upgrade. Bulk ingestion raises scale, privacy/copyright and source-specific licensing issues. |
| [AIMA data](https://github.com/aimacode/aima-data) | Compact educational examples, logic problems and text; repository LICENSE.md states CC BY 4.0. | Used the classic Zebra clue set to implement the narrowly scoped offline CSP solver; attribution and limitations are documented in [v0.99-aima](../v0.99-aima/README.md). No source dataset file was copied into Grove. |
| [AIF360](https://github.com/Trusted-AI/AIF360) | Apache-2.0 fairness metrics and bias-mitigation toolkit. | Useful reference for future well-defined fairness audits; not a corpus or ready-made measure of generative-answer fairness. |
| [FiftyOne](https://github.com/voxel51/fiftyone) | Apache-2.0 visual dataset/model curation and evaluation. | Poor runtime fit for text-focused Grove. Borrow error-slicing ideas without adding the dependency. |

## New leads

| Repository | What it offers | Recommendation |
|---|---|---|
| [google/vertex-ai-nas](https://github.com/google/vertex-ai-nas) | Apache-2.0 (except third-party tutorial folder) Vertex AI Neural Architecture Search code; searches architectures against accuracy, latency, memory or custom metrics. The README directs users to Google Cloud Vertex AI docs. | Not a practical Grove dependency: it orchestrates cloud NAS/training and task-specific search spaces, while Grove is a constrained local assistant with no Vertex AI setup. Do not install or launch cloud jobs. The general multi-objective idea is useful: evaluate accuracy, latency and memory together on the target device; Grove already has portable timing/benchmark scripts, so continue using them rather than importing this framework. |
| [NVIDIA-NeMo/Nemotron](https://github.com/NVIDIA-NeMo/Nemotron) | Apache-2.0 developer hub for model training recipes, evaluation, synthetic data and deployment; advertises 120B/30B-class model families and GPU-oriented recipes. | Useful research reference; not a drop-in for constrained local runtime. Code license does not imply model-weight or data rights: inspect each asset's terms. No feasible run on this host. |
| [Awesome-Datasets-Hub](https://github.com/ahammadmejbah/Awesome-Datasets-Hub) | Index of datasets across medical, NLP, multimodal, reasoning and evaluation domains; tables aggregate license claims. | Discovery index only. Verify candidate's exact version and license at its primary source. Medical QA is a distinct, high-stakes evaluation and must not imply clinical competence. |
| [Awesome-Jailbreak-on-LLMs](https://github.com/yueliu1999/Awesome-Jailbreak-on-LLMs) | Bibliography/index of attacks, defenses and evaluations, including RAG/multi-turn attack surfaces. | Use as defensive threat-model research. Avoid importing attack payloads or implementing jailbreak methods. A future audit should use benign abstract probes and explicit scope. |
| [CommonstackAI/UncommonRoute](https://github.com/CommonstackAI/UncommonRoute) | MIT local proxy for per-request routing among cloud API models. Current README describes metadata, embedding/classifier and structural signals, fallback/escalation when uncertain, local feedback overlays, and a dashboard. It reports a specific 100-case held-out SWE-bench Verified result; this is the project's claim, not reproduced here. | The architecture is relevant if Grove later supports multiple configured remote/local generators with measured quality/cost tiers. Not a drop-in for today's assistant: Grove's user selects one model, its main advantage is reducing paid API spend, and no provider credentials or model-pool configuration are present. Installing it would add a second proxy, dependencies (including sentence-transformers/XGBoost), protocol/provider complexity and a separately run server. I cloned/read source only; did not install or execute it. |

## Use as research only

Jailbreak research is a bibliography for threat modeling. No changes to runtime behavior or safety policy are made on the basis of this list without an explicit, scoped request.

## What transfers to Grove now

Grove already performs per-request dispatch to specialized deterministic tools and uses confidence-thresholded semantic answer transfer. The reusable idea is **measured, uncertainty-aware routing**, not adopting their provider proxy wholesale. A future local-model selector should be opt-in, require explicit model capability/latency metadata, and be benchmarked paired on Grove's held-out query set before it affects answers; with current empty `settings.json` model inventory, choosing among unconfigured providers cannot be evaluated honestly. No runtime behavior changed from this link.

## Remaining recommendations

1. Obtain the official Wizard of Wikipedia split before claiming an evaluation; its archive cannot be reached from this environment.
2. Consider extending AIMA-based solver coverage to other small, clearly licensed logic tasks.
3. Keep factual QA, dialogue quality, and safety/fairness measurements distinct. Report coverage, evidence support, errors and abstentions separately; benchmark scores do not establish broad intelligence or high-stakes readiness. No safety-policy change was made here.
