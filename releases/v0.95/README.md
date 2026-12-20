# Selective rereading pilot (not deployed)

Following [v94](../v0.94/README.md), retry low-scoring extractions using either the isolated first passage or short sentences from competing passages. On 200 further cases, 78 second scores and 22.4s extra compared to 69.8s initially, 141 correct before and after (one fix, one loss). Quote matches fell from 150 to 146. `always_switch` is the counterfactual of always trusting the second reader on those 78, not the measured policy. No improvement to justify deployment.

With the same database as v93: `OPENBLAS_NUM_THREADS=1 python compare95.py /tmp/sci79 "$d/bench.db" 800 200`.
