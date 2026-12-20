# Open-model implementation review: accuracy ideas for Grove

Reviewed 2026-12-18. Goal: inspect open implementations for techniques transferable to Grove, without importing model weights or using PopQA answers for training/tuning. No safety behavior changes.

## Repositories examined

- [`allenai/OLMo`](https://github.com/allenai/OLMo), checkout `090253dac6688f2532509daa7aa2eb5fae50e956`: useful historical model/training source, but its README explicitly says the repo is out of date and points to OLMo-core. It documents staged pretraining/midtraining and periodic downstream evaluation, but those are not practical direct changes for Grove: this project is a modular local assistant, not a base LM being trained on trillions of tokens.
- [`allenai/OLMo-core`](https://github.com/allenai/OLMo-core), checkout `adeccd3654097d6b8541f65fce5de53b68551c95`: current building blocks and official OLMo 2/3 training scripts. Training requires specialist GPU infrastructure. Its useful engineering lesson for us is repeated, explicit downstream evaluation during experiments, rather than adopting its distributed training machinery.
- [`AkariAsai/self-rag`](https://github.com/AkariAsai/self-rag), checkout `1fcdc420e48f50a7d7ab1ece5494221b93252e99`: most relevant accuracy idea. SELF-RAG makes retrieval conditional and separately judges passage relevance, evidence support, and response utility. However, the published implementation relies on a specially trained generator with reflection tokens, a critic-generated training corpus, and large-model inference. We cannot reproduce those mechanisms by merely copying the inference code into Grove.
- [`HuskyInSalt/CRAG`](https://github.com/HuskyInSalt/CRAG), checkout `de7c2961ae624a1483a138c5798e1f6d0c4fb0e0`: closest implementation match for a corrective-retrieval experiment. It routes among correct/incorrect/ambiguous retrieval classes and can bring in external search when local evidence is poor. Its paper implementation depends on a trained retrieval evaluator (weights are linked externally, not in the checkout), LLM components and external-search infrastructure, so copying the original system is not a practical offline Grove patch.
- [`EleutherAI/lm-evaluation-harness`](https://github.com/EleutherAI/lm-evaluation-harness): valuable for standardized, versioned, disaggregated evaluation; not an answer-generation technique by itself.

## What transfers—and what does not

Grove already has a retrieval/evidence stack: `blend99.prose` ranks candidate passages, `multiread99` extracts candidate spans, and `verify99` estimates question/span support. The Local tools fallback already requires relevance, selector-confidence and verifier thresholds. So a naive “add a verifier” port from SELF-RAG would duplicate current mechanisms; SELF-RAG's learned reflection tokens cannot be substituted with a handcrafted label without training data and independent validation.

The actionable next idea is an **abstaining corrective-retrieval experiment**, inspired by CRAG/SELF-RAG: treat retrieval relevance and answer support as separate signals, and if the first passage set is weak, try a distinct local source/retrieval path before abstaining. This should be evaluated on a disjoint licensed evidence-QA set with answer labels held out from all development and tuning. We did not wire in a second pass yet: current `blend99` returns only its chosen answer, and no second independent corpus/retriever plus safe source-priority policy has been selected. Blindly retrying the same indexes would mostly add latency and potentially contradictory evidence.

## Smoke test of current retrieval (not an independent benchmark)

To see whether retrying existing sources is immediately promising, I sampled 60 answerable questions from the local `/tmp/dev100` SQuAD-style file (shuffle seed 20261218) and ran the existing `pilot_prose99.search`. It returned an extracted answer on all 60, but only **3/60 exact normalized answer matches**; gold text appeared somewhere in the retrieved candidate pool for **11/60**. The current production guard `_reference_passage` accepted only **1/60** in a separate 60-question slice (seeded continuation of the same shuffled list), and that answer was not exact. Source overlap includes `SQuAD train` in Grove's indexed evidence, so this is **not** independent validation; it is a cautionary smoke test, not a claim about broad accuracy and not used to fit thresholds. It suggests retrieval recall and extractive ranking are both weak enough that a blind retry of the same corpora is unlikely to solve the issue.

## Local open-model probe (evaluation-only)

The checkout already contains the quantized `Qwen3-0.6B-Q4_K_M.gguf` and `.venv` has `llama-cpp-python 0.3.16`, so I compared that different model directly with Grove rather than downloading another model. On the same first 100 questions from the fixed PopQA shuffle (seed 12018; 3 exact normalized NQ-training duplicates excluded), with a concise-answer prompt and exact alias scoring:

| Diagnostic | Exact alias matches | Substantive attempts | Attempted accuracy |
|---|---:|---:|---:|
| Grove Local tools / Default | 13/100 | 21/100 | 61.9% |
| Qwen3-0.6B direct answer | 13/100 | 52/100 | 25.0% |
| Simulated Qwen fallback when Grove returned Guide | 21/100 combined | Not reliably classified in the first pass | Not reported |

**Correction:** the original comparison counted every non-empty Qwen completion as an attempt, including explicit “I do not know” and “not specified” responses. Rechecking the same deterministic sample found **48/100 such nonanswers**, so the reported 100/100 attempt count and 13% attempted accuracy were wrong; the exact-match count remained 13/100. In a paired simulation, Qwen supplied 8 exact answers on questions where Grove returned Guide, but this is a small PopQA-only diagnostic, not evidence that a production fallback is net beneficial. The model is not generally inaccurate: this sample emphasizes long-tail entity relations and exact aliases, unlike broad/common-knowledge benchmarks. PopQA may also be pretraining-exposed and overlaps Wikidata. I did not change runtime routing or tune thresholds from these answers.

## Decision

No OLMo weights were downloaded, no PopQA answers were used for training or tuning, and no speculative score threshold was introduced. No new inference policy is claimed as an accuracy improvement from this inspection alone. A follow-on data-indexing implementation now adds a pinned WikiMovies/FastKGQA fact graph for movie titles (details and limitations in `releases/v0.99-accuracy/README.md`). This is a scoped knowledge-coverage addition, not a learned Qwen improvement, and it has not yet been benchmarked independently. The next model-inspired experiment remains to ground a local Qwen response in an independently retrieved, cited passage and abstain unless existing evidence checks support it; first evaluate on a disjoint licensed non-PopQA benchmark slice with a paired baseline. Keep the existing safety behavior unchanged.
