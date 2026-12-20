# Local source search, not automatic answer replacement

Use `/sources Who painted the Mona Lisa?` to see up to three ranked reference excerpts with provenance. This does not query personal books, use external services or rewrite the question. A relevant passage can still be wrong or unrelated. Links are attribution for historical local snapshots, not live retrieval. Only the search command is deployed. Without cross74 weights or dependencies the command returns lexical candidates without neural reranking.

## Build

From the repository root in Grove's Python environment, run the following once with network access. Existing v16 and v47 databases need not be rebuilt. Follow [v16](../v0.16/README.md), [v47](../v0.47/README.md) and [v85](../v0.85/README.md) for source, attribution, licenses and checksums. 213,796 indexed rows from Wikipedia / SQuAD train **contexts only**, Simple English Wikipedia and WordNet glosses. Title aliases are joined, not additional documents. Quiz archives were not indexed. Databases and neural weights are ignored, not shipped.

```
python build16.py
python library47.py
python evidence97.py
# Optional neural ranking, as in v74:
python -m pip install tokenizers==0.21.4 onnxruntime==1.20.1
python cross74.py
```

## Evaluation

Use the same external [v89 general trivia file](../v0.89/README.md), shuffled seed 89, hidden choices. Questions can refer to unseen choices. Open-domain trivia is not representative of all ordinary chat. A full prompt was not used as a lookup key; overlap with the source prose or prior model training is not ruled out.

* `compare97.py`: v89 first 100 reused. Top ten BM25 candidates contained the normalized target on 25. MS MARCO cross-encoder + MobileBERT gave 12 exact. Pilot thresholds use maximum retrieved relevance, not calibrated confidence in an answer.
* `compare98.py`: second search emphasizing body terms and sentence windows, same 100; 26 contained, 9 exact. Rejected.
* `transfer98.py`: next unused range 200–399. Simulated replacement of Coder responses when the specific extracted passage scored at least 5. Original 23/200 vs 25/200; 6 fixed, 4 lost. Of 46 replacements only 11 were exact. No change to default assistant. Relevance is not confidence in correctness.
* `search98.py`: range 400–699. Compare displayed title + excerpt substring presence after train06 normalization. `/library47` 26/300 first, 39/300 top three. `/sources` 50/300 first, 61/300 top three. New system uses a larger corpus, stemming, neural ranking and different excerpt windows; this is not an isolated reranker test. A matching string is not proof or answer accuracy.

To replay experiments, also install [v20 reader](../v0.20/README.md) and [v11 Coder](../v0.11/README.md). Replace `/tmp/general89` with the v89 JSON path.

```
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2
python compare97.py /tmp/general89 0 100
python compare98.py /tmp/general89 0 100
python transfer98.py /tmp/general89 200 200
python search98.py /tmp/general89 400 300
```
