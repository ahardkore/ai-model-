# Commands behind the larger-corpus records

Run from the repository root with the venv that has numpy 1.26.4. Each record JSON stores its recipe, seed, learning rate, width, layers, heads, context, steps, warmup, clip, RoPE flag and the NumPy/Python versions, so every run can be repeated from its JSON. `OPENBLAS_NUM_THREADS=1` was set for all runs (2 vCPUs).

1. Corpus: `python experiments/ai-model-patch/bench/corpus_large.py` (then `--verify`). Shards and weights live under `experiments/ai-model-patch/data/` (Git-ignored).
2. Main grid, learning rates set in advance (`bench/scale/w128-{plain,lean}-s{1,2,3}.json`, summary `w128-summary.json`):
   `python -u experiments/ai-model-patch/bench/scale_sweep.py --tag w128 --seeds 1,2,3` (plain .003, lean .006)
3. Learning-rate checks:
   - seed 1, plain .0015 → `w128-plain0015-plain-s1.json`, and seeds 2–3: `scale_sweep.py --tag w128-plain0015 --recipes plain --lr .0015 --seeds 2,3`
   - seed 1, lean .003 → `w128-lean003-lean-s1.json`, and seeds 2–3: `scale_sweep.py --tag w128-lean003 --recipes lean --lr .003 --seeds 2,3`
4. Wider point, width 192 / 3 layers, seed 1 (plain .0015, lean .003, run in parallel):
   `python -u experiments/ai-model-patch/bench/scale_run.py --recipe plain --lr .0015 --seed 1 --width 192 --out experiments/ai-model-patch/bench/scale/w192-plain-s1.json --weights experiments/ai-model-patch/data/weights/w192-plain-s1.npz`
   and the same with `--recipe lean --lr .003`.
5. Tables: `python experiments/ai-model-patch/bench/scale_report.py w128 w128-plain0015 w128-lean003 w192`

Superseded records in `superseded/` came from an earlier scoring method (held-out text overlapping training; prefix-only validation). Do not cite them.
