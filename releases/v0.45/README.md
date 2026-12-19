# Phrase-assisted manual QA

`/manualqa45` uses the same optional v0.20 reader and v0.42 weights. When the strongest stemmed three-content-word phrase hit is absent, prepend it to the shortlist and drop the last row. Reread without a leading section label only when the reader chose the label itself. Expand adjacent publication identifiers and trim introductory wording for certain questions. The original `/manualqa43` remains available.

`OPENBLAS_NUM_THREADS=1 python compare45.py` reproduces narrow.json against stored v0.43 predictions: v0.44 exam 35→39/40; earlier v0.22 exam 20→20/20. Both now development retests after error inspection, not independent evidence. `retest.json` records the rejected variant using bigrams and trigrams and stripping all section labels (two losses). No reference changes. See v0.21 for sources.

`math64.json` is the first completed paired v0.35 segment, not a new exam. The rerun baseline was 24/64 vs the historical 23/64; retain both measurements. No causal claim about the discrepancy. The rest of the run is not included.
