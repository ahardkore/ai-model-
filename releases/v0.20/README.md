# Optional contextual passage reader

Tested on Linux x86-64, Python 3.11 and NumPy 1.x. In the project venv:

```
python -m pip install 'numpy<2' tflite-runtime==2.14.0 tokenizers==0.21.4
python fetch20.py
```

Use `/extract20 passage | question` or the MobileBERT button in Read & learn. After installation no network is needed. Original `/extract` stays available. The answer is a span, not a check that the question is answerable. First 64 question pieces, 384-token windows with 64-piece overlap, highest sum of start and end logits across windows, at most 30 answer pieces. Two CPU threads. Unverified on Pi; wheel availability varies.

Model and vocabulary only from https://github.com/cppxaxa/py_mobilebert_qa_pretrained/tree/fc995d29b31246f014321d3090c11977cd588c1e (MobileBERT, Sun et al., 2020). Pinned checksums in fetch20.py. Not bundled. Check rights before redistribution; the upstream training history was not independently verified.

```
OPENBLAS_NUM_THREADS=1 python compare20.py /tmp/dev-v1.1.json 1000
OPENBLAS_NUM_THREADS=1 python route20.py /tmp/src08/nqdev
```

First command: random sample without replacement, seed 2020. Same supplied passages and best-reference metrics for Grove v0.19 and MobileBERT. Previously evaluated development set, not a blind or full-split result. Median wall time excludes model loading. SQuAD 1.1 Rajpurkar et al., Wikipedia contributors, CC BY-SA 4.0 as in v0.6.

Second: requires optional v0.14–16 indexes and packs. Same 68 switches as v0.17; replace just the final span reader. `reader_only` is the original compact diagnostic, not a standalone MobileBERT score. The hybrid lost seven net answers and is not enabled. NQ-Open results CC BY-SA 3.0, Google/Kwiatkowski et al. and Lee et al., see v0.13.
