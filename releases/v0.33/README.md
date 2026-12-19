# Multi-passage answer selection

Install the optional MobileBERT reader (v0.20). `/manualqa question` queries the bundled v0.21 excerpts. `/wikiqa question` requires `python build16.py`. Both compare up to four independent spans using start plus end logits minus twice the log of one-based rank. Scores are not calibrated probabilities. Source excerpts are carried with answers; text overlap is not proof of factual correctness. No weights changed.

```
OPENBLAS_NUM_THREADS=1 python compare33.py
OPENBLAS_NUM_THREADS=1 python compare33.py /tmp/dev-v1.1.json
```

Manual: v0.22 diagnostic, old first result + MobileBERT vs Porter-stemmed search and four candidates. Wikipedia: seed 33 sample of 300 SQuAD dev questions. To test retrieval with the reference texts available, a temporary copy of wiki16.db includes all 2,067 distinct development title/context pairs, no questions, labels or supporting IDs. Not the deployed 70,964-passage corpus. Old = rank17 top passage + Extract v0.10, not the optional large model. Both use identical expanded index. Single_mobile_vs_four isolates the effect of span selection on the same shortlist. Reference source means exact paragraph identity, not citation entailment. Both experiments are development diagnostics, not blind evidence, and do not measure general open-domain QA.

See v0.16, v0.20, v0.21 for source and setup. SQuAD 1.1 Rajpurkar et al. and Wikipedia contributors, CC BY-SA 4.0 for derived wiki results.
