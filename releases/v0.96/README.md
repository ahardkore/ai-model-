# Answer-first multiple choice

After [hybrid indexing](../v0.93/README.md), `/bookchoice Which planet is red? | Venus | Mars` first runs the v94 extractive reader on just the question. If the span matches exactly one choice after case, whitespace, leading English article and trailing punctuation normalization, use that option and its complete source paragraph (Reader match). Otherwise keep v83. No additional training. Readers can still extract incorrect phrases; neither matching nor quotation implies entailment. The question-only pass adds latency. Use `/bookchoice83` for the prior fast path; this also runs automatically on non-indexed libraries or missing model dependencies.

## Paired comparison

Same [SciQ snapshot, shuffled options and corpus](../v0.79/README.md). Exclude first 2,000 questions and repeated nonempty target paragraphs as in v93. Skip 300 v93, 500 v94 and 200 v95 cases. Two consecutive 600-question batches, same frozen selectors. No options passed to retrieval or span prediction. Missing support still counted. Each citation checked against original chunk text. This is a reused open-book collection (including earlier v83 evaluations), not the official test split, unseen books or general chat.

| Metric | First 600 | Next 600 | Total |
|---|---:|---:|---:|
| Correct choice | 513→547 | 490→533 | 1003→1080 |
| Quote substring of reference | 366→424 | 367→415 | 733→839 |
| Both | 363→422 | 364→412 | 727→834 |
| Entire reference text | 357→420 | 359→407 | 716→827 |
| Displayed related text | 548→578 | 528→561 | 1076→1139 |

Correct choices: 78 fixed, one lost. Quote matches: 126 fixed, 20 lost. Scoring by option index. Text matching can reward repeated text and miss alternative relevant passages. 90% pooled is a point estimate, not a lower bound. Elapsed times include both selectors and verification.

With the same database as v93 and the v94 model:

```
sha256sum -c releases/v0.96/frozen.sha256
OPENBLAS_NUM_THREADS=1 python compare96.py /tmp/sci79 "$d/bench.db" 1000 600
OPENBLAS_NUM_THREADS=1 python compare96.py /tmp/sci79 "$d/bench.db" 1600 600
```
