# Passage reading and question transfer

Select the v0.11 optional backend for `/extract passage | question`. Exact substring matches include context; generated nonmatches are labeled. `/extract10` keeps the compact reader. `/related question` ranks NQ training examples; `/related09` uses the previous ranking. These are examples, not verified facts.

From repository root with v0.8 packs installed (all packs, as FTS statistics depend on the database), v0.9 embeddings, v0.11 backend, PyTorch and NumPy:

```
export OPENBLAS_NUM_THREADS=1
python compare13.py reading /tmp/dev-v1.1.json 64 1313
python compare13.py fact /tmp/src08/nqdev 64 1313
python train13.py /tmp/src08/nqdev
```

Reading compares Extract v0.10 to generated short answers using the same normalized SQuAD exact-match scorer. 43/64 (approximate Wilson 95% interval 55–77%). Not proof of 60% across the full development set. Fact compares v0.9 top-one transfer with Qwen prompted using three v0.9 examples; rejected after 10 vs 14 correct. Previously evaluated datasets; pretrained exposure unknown.

Rank: seed 13, 14k NQ training queries, exclude identical normalized stems, retain 5,423 groups with 40 candidates and at least one same normalized answer. Equal target mass among matches, 12 epochs. No development labels in training. New candidate generation uses up to 16 terms instead of two; new scoring uses semantic alignment, lexical features and answer agreement. Comparison changes both stages. Same 2,610 development questions after the first 1,000 as v0.9. pool40 counts any matching value in the new candidate list, not accuracy. Old pool contained 774 matches. New pool contains 1,033; neither can meet 45% by reranking alone. The new top result loses 103 previous hits. No claim of independent validation.

NQ-Open by Google / Kwiatkowski et al. and Lee et al., https://github.com/google-research-datasets/natural-questions (CC BY-SA 3.0; derived rank weights and NQ results under same license). See packs/catalog.json and v0.8 for provenance. SQuAD 1.1 Rajpurkar et al., CC BY-SA 4.0, see v0.6; reading results under same license.
