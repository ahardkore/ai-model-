# Reading a library with or without choices

Import books in the dashboard, then ask `/readbooks Which planet is called the Red Planet?` or `/readbooks 2 Which planet is called the Red Planet?` for just book 2. Uses [optional MobileBERT](../v0.20/README.md). `/findanswer` continues to use v73. Answers are extracted spans, not generated explanations. An irrelevant match can still yield a confident-looking quotation.

`/bookchoice Which planet is called the Red Planet? | Mars | Venus` now uses v83. `/bookchoice79` retains the previous selector. Neither requires MobileBERT. v83 first searches individual paragraphs and scores distinctive option mentions, with v79 fallback on ties and weak evidence. It joins fragments within the same book section; a range such as #3–4 identifies a quotation spanning chunks. The two modes build separate SQLite FTS5 indexes on first use, which takes extra disk space and time. Removing the book clears both indexes. Existing source chunks and numbers are unchanged.

## Measurements

Same [SciQ CSV, eligibility, import, shuffle and limitations as v79](../v0.79/README.md). The imported library contains supporting material by design. Reused external data, not the official test split, independent validation or a test of unaided knowledge. No training or new model weights. Both methods in each comparison use identical questions and books.

| Experiment | Cases | Old → new correct | Quotation contained in supplied reference | Both |
|---|---:|---:|---:|---:|
| v80 packing pilot vs v73 | 100 | 60 → 60 | 62 → 70 | 46 → 51 |
| v81 paragraph pilot vs v73 | 100 | 60 → 66 | 62 → 73 | 46 → 54 |
| v81 free response vs v73 | 400 | 235 → 247 | 219 → 268 | 161 → 195 |
| v84 joined free response vs v73 (not deployed) | same 400 | 235 → 242 | 219 → 267 | 161 → 191 |
| v82 option pilot vs v79 | 500 | 420 → 428 | 304 → 309 | 303 → 307 |
| v83 joined option pilot vs v79 | same 500 | 420 → 432 | 304 → 306 | 303 → 304 |
| v83 joined options vs v79 | 11,070 | 9,293 → 9,463 | 6,650 → 6,850 | 6,585 → 6,781 |

Free response never receives choices. It scores normalized exact match against one reference, so valid alternatives can miss. v81 packs up to six BM25-ranked paragraphs into a token budget, comparing start/end logits only inside each source; oversized leading paragraphs use the sliding reader. The pilot used v80's string-based span location before switching to token offsets for the 400-case run. Mean token F1 rose from 69.68% to 73.93%; total solver time 214.2→111.8 seconds excluding import and model loading, one run on this host. 32 fixed, 20 lost. All 400 returned verbatim quotes in both modes. v84 reused those questions; v81 remains the live free-response reader.

On the larger option comparison, 310 fixed and 140 lost. Full reference equality rose 5,017→6,626, with 2,087 gains and 478 losses. All displayed quotations were checked against their original chunk(s). The source column above checks text containment, **not** the stricter v79 offset metric. A repeated or very short fragment may match multiple sources. Missing references count as source misses. None of these checks establishes entailment.

## Reproduce

Fetch `/tmp/sci79` as in v79, install MobileBERT for free response, then run from repository root:

```
export OPENBLAS_NUM_THREADS=1
for v in 81 83 84; do sha256sum -c releases/v0.$v/frozen.sha256; done
python compare80.py /tmp/sci79 0 100
python compare81.py /tmp/sci79 500 400
python compare82.py /tmp/sci79 0 500
python compare83.py /tmp/sci79 0 500
python compare83.py /tmp/sci79 500 11070
python compare84.py /tmp/sci79 500 400
```

JSON reports are in each corresponding release directory. v81's original pilot predates the final span decoder.
