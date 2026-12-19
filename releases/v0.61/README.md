# Two-document date comparison

`Who was born first? | A :: A (May 1, 1860December 24, 1929) | B :: B (1871–1901)`

Recover the missing separator between full month-first dates before comparing years. This change is scoped to document comparisons. Same-year ties and missing years still use the existing reader.

`OPENBLAS_NUM_THREADS=1 python compare61.py /tmp/leg29` reuses [v52](../v0.52/README.md) sources and setup, with the optional MobileBERT fallback. Seed 52, unique historical legislator titles with supplied WikiBio summaries, different reference birth years. First 100 generated questions (development retest) 68 → 97; next 300 pairs with different titles 219 → 290. Compare normalized exact title answers including fallback. Identical results on rerun. The additional group uses the same question template and source distribution. This is not broad multi-hop accuracy, a retrieval test, or a death-date benchmark.
