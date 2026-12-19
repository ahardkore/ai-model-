# Cited answers from imported books

Use `/findanswer question` across the session or `/findanswer 2 question` for book 2. The existing full-text search supplies up to 12 chunks. Split long chunks on paragraph breaks when there are at most six paragraphs. The [v42](../v0.42/README.md) ranker compares the resulting passages. The compact fallback reads the highest-ranked passage with Extract19. With [MobileBERT installed](../v0.20/README.md), compare up to two spans by reader score plus retrieval score minus twice log(1 + zero-based rank). Apply v43 boundary refinements only when still in the excerpt. The displayed citation belongs to the winning chunk. No model download on request. These are predictions: a quote can be verbatim and still answer a different question.

## Evaluation

Use the Stanford SQuAD 1.1 development JSON (Rajpurkar et al. and Wikipedia contributors, [source and CC BY-SA 4.0 terms for derived results](../v0.6/README.md)). From repo root:

```
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
sha256sum -c releases/v0.73/current.sha256
python compare73.py /tmp/dev73 400 first
python compare73.py /tmp/dev73 400 confirmation
python compare73.py /tmp/dev73 400 compact
```

Import all 2,067 distinct source paragraphs as a single temporary TXT book without questions or answers. Check lossless reconstruction from 1,068 chunks. For each question, search the entire book, not a supplied gold paragraph. Baseline: legacy first search result and Extract10. Exact answer: best normalized reference match. Reference chunk: original annotated answer offset falls entirely inside the cited chunk. Joint requires both; it does not prove entailment. Verbatim checks answer in quote and quote in chunk. All questions count, including missing results.

| Sample | Exact answers | Reference chunk | Joint |
|---|---:|---:|---:|
| Seed 73, MobileBERT | 143 → 289 | 320 → 350 | 143 → 288 |
| Seed 74, MobileBERT | 147 → 283 | 308 → 340 | 141 → 278 |
| Seed 74, compact | 147 → 160 | 308 → 326 | 141 → 152 |

Seed 74 excludes every original source paragraph queried in seed 73; both search the same collection. Compact and MobileBERT seed 74 use the same questions, not additional examples. `frozen.sha256` records historical pilot code digests before adding compact mode and checking refined answers; `confirmation.sha256` records the confirmation run; `current.sha256` includes the v74 evaluator hook. No weights fit in this experiment. This is a reused development corpus, not blind validation or a test of arbitrary books. The observed 71.5% combined exact and 86.25% reference-chunk rates are below 85% reading and 95% citation targets, respectively.
