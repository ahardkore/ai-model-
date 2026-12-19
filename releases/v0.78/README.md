# Default manual reader

Try `/manualqa What type of thinking examines problems from a fresh perspective?` or `Army manual: Who conducts platoon training meetings?`. Requires [optional local MobileBERT](../v0.20/README.md). `/manualqa33` retains the previous default; `/manualqa45` retains the previous phrase-aware reader. No change to Wikipedia, generic book or document comparison defaults.

`OPENBLAS_NUM_THREADS=1 python compare78.py` replays [v22](../v0.22/README.md), [v44](../v0.44/README.md) and [v77](../v0.77/README.md) against the same bundled excerpts. Stored answers and excerpt IDs are only used for scoring. v78 expands short spans using nearby nouns from the question and qualifying phrases present in the quote. A broad version appended verbs (broad.json); the narrower version avoids those four errors. Both were developed after inspecting misses. The v45→v78 increment is 123→127 answers. No new weights.

Against the old v33 default: 109→127/128 exact answers, 117→127 exact source IDs, 107→126 both, zero regressions on each measure. One answer differed by “over” and one correct answer cited a different excerpt with the same course reference. No manual scoring overrides. Both nominal confidence bounds exceed the numeric targets but the audit remains blocked for lack of independence. Do not infer general QA performance or coverage of manuals beyond the indexed excerpts.
