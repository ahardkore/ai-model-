# Intent robustness

`/intent` now repairs unknown ASCII words with a unique internal adjacent swap seen at least twice in CLINC training. No query rewriting in command execution or `/utility`. May misread names. Only tests intent labels, not tool use. Source and modified count vocabulary: Larson et al., CLINC150, CC BY 3.0, see [attribution and license](../v0.27/README.md).

Run `OPENBLAS_NUM_THREADS=1 python compare34.py /tmp/clinc27` with the v0.27 input to regenerate vocab.json and recovery.json (redirect stdout). Same normalized exclusion and baseline as v0.27's learned model. Seed 34, one random distinct internal adjacent ASCII letter swap per eligible query (13 ineligible). Synthetic stress test designed around this error type, not independent or representative of all real typos. Clean correctness unchanged, not necessarily identical labels. No 98% pass.

Rejected alternative: train34.py fits ridge regression on binary 3–5 character features via SciPy CG and selects blend on validation. Run with same input then typo34.py for results.json and typos.json respectively. Optional 15 MiB checkpoint not shipped. Tied clean with 41 losses and inferior on swaps.
