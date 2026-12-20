# Local CSV questions

Use unique nonempty headers, rectangular rows and at most two million characters.
Use `count rows`, `sum Profit`, `average Profit`, `min Profit` or `max Profit`,
optionally followed by `where Region = West`. Equality ignores case and folds whitespace.
Use consistent numeric units; no conversion. Named lookups match across other columns.
Only the first 20 values and 10 row numbers display. Learned fallback inside `/table`
is limited to 24 fields, 1000 rows and 500 question characters. Not ordinary chat.

`python check_table99.py` compares Assistant.ask to SQLite across 50 seeded synthetic
CSVs, two regions and five fixed templates: 500/500 numeric matches. This tests
execution, not natural language understanding.

Pasupat & Liang (2015), WikiTableQuestions, upstream archive
https://codeload.github.com/ppasupat/WikiTableQuestions/tar.gz/7d455a5a707b96341ef72aff9428749d443d8aa9
SHA256 e96b3957ce20c4aa619a1863cfd09cbc803fea0380b102e092b9ce1d215c8b84.
Extract csv and data under ROOT. With numpy 1.x and sklearn 1.6.1, set
OPENBLAS_NUM_THREADS=1 and OMP_NUM_THREADS=1. Run `python train_table99.py ROOT`
or use bundled weights, then `python eval_table99.py ROOT` and `python retest_table99.py ROOT`.
Custom normalized answer-set equality, not official scoring. Frozen ranker 1423/4344
on 421 unseen tables; only 2466 answers reachable. Same split with chat parser and
limits (before output truncation, no import step) scored worse; see retest.json.
Only four direct matches in the initial retest. Do not extrapolate template scores.
The patches here restore pre-table assistant and book modules for historical checks.
