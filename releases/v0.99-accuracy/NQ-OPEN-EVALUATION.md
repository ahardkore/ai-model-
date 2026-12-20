# NQ-Open development-sample diagnostic

Reviewed 2026-12-20. The purpose of this run was to measure Grove's actual **Local tools / Default** route rather than the low-level passage extractor in isolation.

## Protocol

- Dataset: original NQ-Open dev split from [`google-research-datasets/natural-questions`](https://github.com/google-research-datasets/natural-questions), `nq_open/NQ-open.dev.jsonl` (3,610 records), CC BY-SA 3.0. Cite Kwiatkowski et al. (2019) and Lee et al. (2019).
- Evaluation code: [`evaluate_nq_open99.py`](../../evaluate_nq_open99.py).
- Sampling: deterministic shuffle/sample, seed **812**, **100** examples.
- Leakage control: exclude **52** exact normalized questions found in Grove's local NQ training pack before sampling. This does not remove paraphrase overlap or pretrained-model exposure.
- Runtime: `Assistant.ask` with **Local tools**, **Default**, and `preview-packs.db`; answers are generated without reference-answer input. Local tools does not load a generator model.
- Scoring: answer aliases are compared to the first output line with Grove's existing `train06.metrics` normalization. Coverage counts non-Guide answers; answer rate and attempted accuracy are reported separately.
- No NQ dev answers were used for training or tuning.

## Result

| Questions | Answered | Coverage | Exact matches | Exact / all | Exact / attempted | Mean token F1 / all |
|---:|---:|---:|---:|---:|---:|---:|
| 100 | 18 | 18% | 9 | 9% | 50% | 0.1058 |

Routes: Guide **82**, Semantic transfer **15**, Reference passages **1**, Literature **2**. Route-specific exact rates: Semantic transfer **9/15 (60%)**, Reference passages **0/1**, Literature **0/2**. Semantic transfer carried all nine exact matches; that is an observation on this sample, not evidence to tune the route using these labels.

A second deterministic sample (seed **202612**, same 100-example size and unchanged code/config/data) returned **18/100 exact overall**, **22% coverage**, **18/22 exact among attempts (81.8%)**, and mean token F1 **0.1867**. Semantic transfer answered 20 questions and was exact on 17 (**85%**); Reference passages answered two and was exact on one. The two 100-example samples overlap on two questions, so do not pool their counts as independent observations. The gap between samples illustrates substantial sampling variability; the scores are diagnostics, not a general factual-accuracy estimate. No thresholds were tuned on either sample.

A later one-shot paired comparison (`evaluate_nq_facts_ab99.py`, seed 20261221, 300 items) excluded both earlier samples and an additional 300-item sample (498 prior questions total) as well as the 52 exact NQ-train overlaps. Disabling the newer Movie/Wikidata/infobox routes yielded **58/300 exact and 73 attempted**; production with those routes also yielded **58/300 exact and 73 attempted**. Thus these routes provided no measurable NQ-Open gain on that sample, despite the separate PopQA entity-centric result; do not infer broad improvement. No per-question output is retained and no thresholds were tuned on these labels.

## Train-only transfer calibration: rejected selector candidates

To check whether a better-learned answer-transfer selector could raise accuracy without touching dev labels, `calibrate_transfer100_train99.py` hashes normalized NQ training questions into train/validation partitions, removes held-out queries from both the candidate pack and dense index, and fits Select65 using only the remaining train partition. Two internal validations found high precision only at very low coverage: bucket 0, 82.2% at 9.0% validation coverage; bucket 1, 85.7% at 4.7% coverage. Candidate models and score cutoffs were frozen before testing on new NQ-Open dev samples that excluded all earlier samples.

The first frozen candidate (threshold 1.0) scored **20/27 exact (74.1%)** on 300 fresh dev questions, versus the existing selector's **50/68 (73.5%)**; overall exact fell from **50/300 to 20/300** as coverage dropped to 9%. The second candidate (threshold 1.5) scored **13/15 exact (86.7%)**, but only answered 5% of the 300 questions; overall exact fell from **50/300 to 13/300** versus the existing selector. Neither was integrated. This reaches 80% only as selective attempted accuracy on very few answers, not as overall QA accuracy. The results do not meet the broader 80% objective and must not be improved by tuning against these dev answers. Training/validation artifacts stayed in `/tmp`; reported dev answers were scoring-only.

Reproduce with the supplied dev file and NQ training pack:

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
  .venv/bin/python evaluate_nq_open99.py /path/to/NQ-open.dev.jsonl \
  --nq-data /path/to/nqtrain --db preview-packs.db --count 100 --seed 812
```

The evaluator returns the source-file SHA-256 so the input revision can be verified. Keep benchmark data and generated per-question outputs outside Git unless distribution rights and policy are reviewed.

## Question-overlap risk audit

Following the QA-Overlap repository's recommendation to stratify QA results by train/test overlap, `audit_nq_overlap99.py` now reports exact question overlaps and nearest training-question embeddings without loading dev answers. Across the full 3,610-record dev file, **52** questions exactly match normalized NQ training questions (the evaluator excludes these). On the same 100 non-exact questions selected by seed 812, the nearest indexed training question had cosine similarity >= **0.90** for **26/100** and >= **0.95** for **16/100**. The median nearest-neighbor cosine was **0.7805**; 90th percentile **0.9715**. Examples are written to the report output for manual review, not stored in the repository.

These are **candidate paraphrases, not confirmed leakage labels**: embedding cosine can capture shared topic/question framing, and QA-Overlap's human/data annotations were not available from this sandbox's reachable hosts. Do not remove examples or adjust scores from these thresholds alone. The result means current NQ-Open transfer metrics could be optimistic and should be treated as contaminated-risk diagnostics until an annotation-backed or manually reviewed split is available.

Run the report-only audit (the default samples 100 non-exact questions to keep the dense scan affordable):

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
  .venv/bin/python audit_nq_overlap99.py /path/to/NQ-open.dev.jsonl \
  --nq-data /path/to/nqtrain --index models/nq64.npz \
  --max-queries 100 --seed 812
```
