# Optional semantic question transfer

Install the NQ pack, then run `python dense28.py` to build an ignored ~95 MiB local index. `/fact28 question` uses the existing film/music shortcuts then transfers the top ranked training answer with its source question. `/fact` remains unchanged. The proposed value may answer a different question. Not verified factual QA.

With v0.8 packs, v0.14/15 optional indexes, Python dependencies and Torch:

```
export OPENBLAS_NUM_THREADS=1
python dense28.py
python train28.py
python compare28.py /tmp/src08/nqdev --fusion
python compare28.py /tmp/src08/nqdev
```

Normalized 256-dimensional Potion vectors over NQ training subjects. Combine top 40 cosine and 40 lexical matches by weighted reciprocal rank, keep 40. Train a new ranker with both source positions and frozen v0.13 scores. Seed 13 training permutation, rows 14000:22000 after the original ranker sample. Remove same normalized question, retain 3162 full groups with a matching answer. Development labels not used in fitting. Same previously examined 2610-question slice as v0.15, not blind. Initial fusion lost nine net hits, learned ranker gained nine. Top-three and pool metrics count NQ matches only; first-answer metrics include optional film and music overrides. No general improvement established. NQ-Open Google/Kwiatkowski et al. and Lee et al., https://github.com/google-research-datasets/natural-questions , derived rank weights and reports CC BY-SA 3.0. See v0.9 for embedding credit.
