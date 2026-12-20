# Indexed answer selection

Use [v93 setup](../v0.93/README.md) and `/indexbooks`. `/readbooks [book number] question` and the ordinary Local tools hybrid fallback now rescore candidate spans. `/readbooks93` retains the previous selection; `/readbooks81` skips hybrid retrieval. No reindex needed. Non-indexed behavior unchanged.

MobileBERT runs once for a packed context. Reuse its start/end logits, taking up to three starts per length (1–30 tokens) per paragraph and retaining the top 24 distinct surface strings ignoring case and outer whitespace. A 60-tree classifier compares 23 features including the original score, word boundaries, question overlap, repetition and passage rank. It selects a verbatim span, not a generated synthesis. Longer leading passages retain the sliding-window path. No second retrieval or query rewriting in this version.

Same [SciQ collection and source](../v0.79/README.md). Training uses first 1,000 shuffled questions (overlap with v93 training): 977 packed examples, 23,448 candidate rows, 1,557 normalized matches. Multiple forms can normalize to one answer. No options passed to the reader; the correct option is used for supervision or scoring. Exclude first 2,000 questions and their nonempty reference targets, skip repeated nonempty targets and the 300 v93 evaluation questions. Compare 500 subsequent questions, including missing support. Same ranked context on both sides. This is a reused open-book collection, not independent general chat or official SciQ test accuracy.

Exact 302→330 (39 fixed, 11 lost); average token F1 73.68→75.50%. Answer plus quote substring of reference 256→274. Quote alone 364→364. All 500 responses quoted original text, not proof of entailment. 485 packed cases, 397 pools with an exact candidate. The other 15 used the existing decoder. Short science answers can favor shorter spans over complete prose; transfer to other domains is unmeasured.

After building the v93 benchmark database with `compare92.py` (same `$d` and `/tmp/sci79`), use scikit-learn 1.6.1 for retraining only:

```
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
sha256sum -c releases/v0.94/frozen.sha256
python train94.py /tmp/sci79 "$d/bench.db"
python compare94.py /tmp/sci79 "$d/bench.db" 500
```
