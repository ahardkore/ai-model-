# Optional Hot 100 performer evidence

Run `python build15.py` once to create the ignored local music15.db (32,804 normalized artist/title pairs, 3,568 chart weeks dated 1958-08-04 through 2026-12-19; chart dates are issue labels, not recording or release dates). Source: Billboard Hot 100 via https://github.com/mhollingshead/billboard-hot-100, pinned revision and SHA-256 in build15.py. No data bundled; check original provider terms before use or redistribution.

`/fact Who sang Poor Little Fool?` looks up the chart credit. Among multiple versions the best US chart peak wins, then most chart weeks; tied candidates fall back to related-question search. A chart credit does not establish who recorded a song first or wrote it. Without the index `/fact` retains v0.14 behavior.

With both optional databases and all v0.8 packs installed: `OPENBLAS_NUM_THREADS=1 python compare15.py /tmp/src08/nqdev`. Same reused NQ-Open development pool, scoring and attribution as v0.14 (Google/Kwiatkowski et al. and Lee et al., CC BY-SA 3.0). First-answer exact matches 614 to 615 / 2610. Eleven routes changed; three corrections and two losses. No evidence of a reliable general accuracy improvement.
