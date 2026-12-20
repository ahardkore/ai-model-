# Facebook Research repository audit for Grove

**Snapshot:** GitHub public-repository API, retrieved 2026-12-18 with `per_page=100`, all pages, sorted by full name. **1,536 public repositories** were returned; **872 archived** and **664 not archived**. Full point-in-time metadata is in [`facebookresearch-repository-inventory.csv`](facebookresearch-repository-inventory.csv). The inventory records names, URLs, descriptions, topics, primary language, declared SPDX license (often `NOASSERTION`), archive status, stars, forks, default branch, and last push date.

## Scope and method

All 1,536 repository records were machine-screened by description, topics, name, and archive status. Six non-exclusive keyword buckets matched 607 repositories at least once: QA/evaluation 177; LLM/NLP/language 126; reasoning/agents 112; retrieval/RAG 31; knowledge/factuality 26; vision/multimodal 292. These counts overlap; keywords are a triage aid, **not a technical audit or quality score**. Sixteen promising or risk-relevant repositories were then cloned at the default-branch tip and their README, root structure, and license notes inspected. No source code, model weights, benchmark data, or dependencies were copied into Grove. The GitHub listing is a moving snapshot; re-fetch before acting on a repository.

The request to audit “all” is addressed at **catalog/metadata level** across every public repository, and by a focused README/license review of the highest-fit shortlist. A 1,536-repository code-level, dependency, security, and dataset-rights audit is not claimed; that needs per-project review. The linked user profile/organization is the `facebookresearch` GitHub account, not a guarantee that every repository is currently maintained by the same group.

## Most beneficial candidates for Grove

| Priority | Repository | Potential value to Grove | Decision / limitations |
|---:|---|---|---|
| 1 | [QA-Overlap](https://github.com/facebookresearch/QA-Overlap) | Provides methods/data for detecting train/test question-answer overlap in open-domain QA. Directly relevant because Grove’s NQ diagnostic currently removes exact normalized question overlaps but cannot rule out paraphrases or answer leakage. | **Read methodology first; adapt a leakage audit, not its benchmark answers.** Archived (2021). Download annotations only after reviewing source dataset terms. This is evaluation hygiene, not an answer-quality model. |
| 2 | [AbstentionBench](https://github.com/facebookresearch/AbstentionBench) | Holistic abstention evaluation across 20 datasets and six scenarios, with response correctness judged separately from abstention. Closely fits Grove’s low coverage and fail-closed passage policy. | **Best evaluation-method candidate.** Repo reports large-model/vLLM requirements (70B/405B examples), an externally hosted FreshQA export, human-validated/LLM judging, and a mixture of dataset terms. Data license was not established from GitHub metadata; review each dataset before use. No tuning on its test labels. |
| 3 | [HalluLens](https://github.com/facebookresearch/HalluLens) | Dynamic evaluation for answerable precise QA, long-context QA, and nonexistent entities; reports correctness and false-acceptance/refusal separately. Helps test the exact failure Grove is guarding against. | **Strong safety evaluation candidate.** Scripts fetch additional corpora (including GoodWiki and medicines data) from external hosts; benchmark/code licenses include noncommercial components and third-party terms. Reproduce only a clean-room, licensed slice after rights and availability review. |
| 4 | [CRAG](https://github.com/facebookresearch/CRAG) | End-to-end RAG benchmark with mock web/KG APIs, varied domains, popularity, temporal dynamics, and categories; scoring distinguishes correct, missing, and incorrect answers. Could test retrieval plus answer integration, not just lexical recall. | **Methodologically strong, not a default data import.** Repository explicitly licenses the project under **CC BY-NC 4.0**. Noncommercial-only; API/dataset acquisition and judge dependencies need review. Do not put the dataset into Grove or use in a commercial product without legal approval. |
| 5 | [FRESCO](https://github.com/facebookresearch/fresco) | Tests rerankers under evolving/contradictory evidence. This is pertinent to Grove’s passage ranking and stale/conflicting source handling. | **Useful design/evaluation ideas.** Majority is CC BY-NC; data intended for benchmarking. Do not reuse its data/optimization code in product builds absent license review. |
| 6 | [RoMQA](https://github.com/facebookresearch/romqa) | Robust multi-evidence, multi-answer QA; useful for source coverage, aliases, and evidence aggregation. | Archived, older DPR/seq2seq setup, data/checkpoint hosted externally. Potential future benchmark; not an inference dependency. License and dataset provenance require individual verification. |
| 7 | [SemiBench](https://github.com/facebookresearch/SemiBench) | Separates extraction quality from downstream QA on semi-structured web pages—useful if Grove adds table/web-page extraction. | Dataset is **CC BY-NC 4.0**; README states QA examples derive from Llama 3.3 and carries a model-naming condition if used to create/train/fine-tune/improve a distributed AI model. **Do not use for training or tuning** without legal review. Not a present priority. |
| 8 | [AssoMem](https://github.com/facebookresearch/AssoMem) | Multi-signal associative retrieval for long-horizon memory QA. Might inform Grove’s memory retrieval rather than encyclopedic QA. | CC BY-NC; includes dataset construction and QLoRA training, comparatively heavy. Consider only for a separate memory-quality project. |
| 9 | [SelfCite](https://github.com/facebookresearch/SelfCite) | Research on citation selection/context attribution; useful conceptual reference for measuring whether citations support claims. | FAIR Noncommercial Research License and model/inference stack; reported improvements use a dedicated 8B model. **Borrow evaluation ideas only**, no weight or code integration. |
| 10 | [GAMUT](https://github.com/facebookresearch/GAMUT) | Two-level rubric evaluation of long-form factual completeness; could assess nuanced research answers beyond EM/F1. | Dataset is CC BY-NC and evaluates long-form/deep research with an LLM judge; not a fast local-tools QA benchmark. Deferred. |
| 11 | [factual_reasoning](https://github.com/facebookresearch/factual_reasoning) | Explores SFT/DPO/GRPO plus factuality verification; relevant research direction if Grove eventually trains a generator. | CC BY-NC 4.0, fairseq2/cluster-oriented training, dependencies and compute are much larger than Grove’s runtime. **No benchmark-answer training**; not a near-term change. |
| 12 | [Atlas](https://github.com/facebookresearch/atlas) | RAG architecture and retrieval-only/e2e evaluation; contains NQ and Wikipedia pipeline lessons. | Distributed GPU system; README describes 11B+ models and indices up to hundreds of millions of vectors. Poor fit for Grove’s small local runtime. Study concepts only. |
| 13 | [Multi-Hop Dense Retrieval (MDR)](https://github.com/facebookresearch/multihop_dense_retrieval) | Recursive retrieval of supporting passages for multi-hop QA. | Archived; historical GPU/HF dependencies and README describes 8-GPU experiments, ~20 GB processed data. Too heavy and dated to port; possible conceptual reference if multi-hop becomes a priority. |
| 14 | [reasoning-memory](https://github.com/facebookresearch/reasoning-memory) | Retrieval of procedural knowledge to support reasoning. | FAIR Noncommercial Research License; builds generated datastore and rollouts, requires external corpora/models. Research inspiration only. |
| 15 | [NEST](https://github.com/facebookresearch/NEST) | Nearest-neighbor speculative decoding aimed at attribution/factuality. | CC BY-NC 4.0 and depends on a model/index stack; decoding optimization is not Grove’s present bottleneck. Defer. |
| 16 | [UniK-QA](https://github.com/facebookresearch/UniK-QA) | Structured + unstructured knowledge representations. | Archived, CC BY-NC 4.0, old FiD/T5 training path and external data/checkpoints. Conceptual reference only. |

### Other notable matches, not prioritized

- [CRAG-MM](https://github.com/facebookresearch/CRAG-MM): multimodal/multi-turn RAG; low relevance while Grove’s measured gap is text fact coverage.
- [AssoMem](https://github.com/facebookresearch/AssoMem): potentially relevant to the memory subsystem, not web QA.
- [CCQA](https://github.com/facebookresearch/CCQA): large web-scale QA pretraining corpus; archived and explicitly a pretraining resource, so not appropriate for current answer-blind evaluation.
- [Sphere](https://github.com/facebookresearch/Sphere): web-scale retrieval and old, archived research stack; far beyond local index capacity.
- [factual_reasoning](above): attractive in principle but currently a training research stack, not a production-ready low-resource accuracy patch.

The remaining catalog is predominantly computer vision, robotics, speech, systems, ad ranking, or domain-specific work. Metadata matches in those areas may still be useful to other Grove features, but they do not address the current measured open-domain QA problem. Absence from this table means “not selected for this QA audit,” not “low quality.”

## Plan

### Phase 1 — establish trustworthy, affordable measurement (next)

1. **NQ-Open leakage audit: first report-only pass complete.** `audit_nq_overlap99.py` preserves the exact-overlap count, samples nearest training-question embeddings, and records the index hash without loading dev answers. On seed 812 it surfaced 26/100 non-exact questions with cosine >=0.90; these are review candidates, not confirmed duplicates. Next add annotation-backed/manual adjudication before using overlap strata in score interpretation. Apply a separately validated overlap protocol to PopQA as well; do not tune the model or thresholds on answer labels.
2. **Extend the NQ evaluator with per-route and per-question artifacts** kept outside Git. Report answer coverage, exact match, token F1, abstentions, route, and a small manually reviewed citation-support sample. Use at least two fixed seeds; retain current runs as baselines (seed 812: 9/100; seed 202612: 18/100, with two overlapping questions).
3. **Use an abstention benchmark only after licensing/data review.** Start with the smallest compatible, openly redistributable slice; do not attempt their 70B/405B cluster stack. If not viable, implement the same clearly defined answerable/unanswerable/correct/incorrect reporting on a licensed local set without copying their examples.

### Phase 2 — improve the bottleneck rather than transplanting a research stack

4. From per-route misses, categorize failures as missing fact, retrieval miss, wrong relation/entity, extraction error, or unsafe acceptance. Keep each category’s examples from the evaluation sample out of training/tuning.
5. Prioritize **deterministic, source-attributed relation coverage** for frequent supported domains; consider conflict-aware reranking ideas from FRESCO only against a separate validation split. Preserve abstention when evidence is missing or conflicting.
6. Use citation-support evaluation ideas from SelfCite/HalluLens without importing noncommercial code, weights, or data. Require evidence to support the claim, not merely contain the answer string.
7. Make one isolated change at a time, run unit/route regression suites, then evaluate on a fresh fixed sample. Report both accuracy and coverage; do not declare success if only attempted accuracy rises while useful coverage collapses.

### Phase 3 — legal, operational, and release gate

8. Before any dataset use, inspect its exact data license, upstream content terms, judge/model requirements, and redistribution conditions. Several high-fit candidates are **CC BY-NC** or have model-specific obligations, which can block commercial/product use.
9. Do not import their training pipelines or benchmark answers into Grove’s packs. Do not add large model weights, raw benchmark datasets, or external binaries to Git.
10. Ship only a small, maintainable change with reproducible benchmark hashes and measured paired results on data not used for development; otherwise keep it as a documented experiment.

## Sources examined

For the 16 shortlisted projects, README and root file inventory were inspected from shallow default-branch clones; license text/README license sections were reviewed where present. Broad catalogue counts and repository metadata come from the GitHub API snapshot captured in the CSV. Repositories are external, mutable, and untrusted; all descriptions above summarize research utility and constraints, not endorsement. No code or data from them was imported into Grove.
