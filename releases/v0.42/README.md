# Hybrid passage ranking

`/manual42 Who conducts platoon training meetings?` returns the first two reranked manual excerpts. No external behavior framework or extra inference package: NumPy, SQLite FTS5 and the existing Potion vectors. This does not replace `/manual` or `/manualqa`.

`OPENBLAS_NUM_THREADS=1 python train42.py /tmp/train-v1.1.json /tmp/dev-v1.1.json` builds separate SQuAD 1.1 train and development paragraph indices, samples 1500 and 500 questions respectively (seed 42). Train on the 1377 reachable full shortlists using regularized listwise softmax. Features: Porter BM25 position, word and local coverage, phrase matches, relative length, semantic alignment. Development retrieval uses only development contexts, not the larger Wikipedia archive. Manual transfer uses all 2260 bundled passages and the reused v0.22 exam. Scores measure exact reference paragraph, not answers. See v0.9, v0.16 and v0.21 for source attribution. SQuAD 1.1 (Rajpurkar et al., Wikipedia contributors), CC BY-SA 4.0 for derived weights and evaluation.

`OPENBLAS_NUM_THREADS=1 python compare42.py` compares normalized manual answers with the same v0.33 reader on the first four rows before and after reranking. Requires the optional v0.20 reader. Neither exam provides fresh independent acceptance evidence.

`/manualqa42` uses this ranking with MobileBERT. 13 to 15 correct of 20, two fixed and none lost on the reused exam.
