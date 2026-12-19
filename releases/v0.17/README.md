# Learned passage ranking

`/evidence` uses the new ranker, `/evidence16` retains the old ranking. Exact title display still bypasses ranking. Both require `python build16.py`. The small NumPy model reranks the same 12 passages with alignment, proximity, phrase and title features. No change to `/fact`.

With the v0.16 inputs and PyTorch installed, run:

```
export OPENBLAS_NUM_THREADS=1
python train17.py /tmp/train-v1.1.json
python compare17.py /tmp/src08/nqdev
```

Seed 17. Hold out 60 SQuAD training articles for ranker evaluation. Sample 5,000 questions from remaining articles; 4,411 have 12 candidates including their annotated paragraph. Train 12 epochs against other candidates. All articles remain searchable. For 1,000 evaluation questions the correct paragraph was in the shortlist 840 times. First-ranked exact paragraph matches 649 → 689. Keeping Extract v0.10 fixed, normalized exact answers 255 → 277. This is an internal ranker test: the existing reader may have trained on these questions. Neither the exact-title shortcut nor the optional large model was scored here.

The separate repeated NQ-Open evaluation uses v0.16's proposed automatic routing, not the interactive command. 68 switches, 3 fixes and 8 regressions, so the rule remains disabled. Reader alone 37/2610. See train.json and facts.json.

Derived rank weights and internal results: SQuAD 1.1, Rajpurkar et al., Wikipedia contributors, CC BY-SA 4.0, sources and text processing in v0.16. NQ-Open results: Google/Kwiatkowski et al. and Lee et al., CC BY-SA 3.0 as in v0.13.
