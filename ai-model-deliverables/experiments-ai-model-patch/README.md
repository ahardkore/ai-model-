# Reverse-engineering nanochat and porting its training recipe into `ahardkore/ai-model-`

Target: [`ahardkore/ai-model-`](https://github.com/ahardkore/ai-model-) at `fd4f330`, the
"Pi AI starter" whose trainable model is the NumPy character-level transformer in
`tiny.py`. Reference: [`karpathy/nanochat`](https://github.com/karpathy/nanochat) at
`92d63d4e8bb4df75c3b71618f31ddde2378b2bcd` (MIT). Deliverable: `tiny-modern.patch`,
a local patch that adds seven opt-in training options, a Muon/AdamW optimizer module,
tests, and README documentation — with measured validation-loss improvements and
bit-identical behaviour for every existing invocation.

## Result in one line

Same parameters, same tokenizer, same corpus: **2.660 → 2.437 mean held-out
cross-entropy (−8.4%)** at width 64 / 2 layers / 800 steps, and −11.2% at width 128 /
3 layers, for about 10–20% more wall clock on 2 CPU cores. The Muon optimizer was
ported faithfully and measured: at equal wall clock it ties plain AdamW and loses on
equal steps, so it ships opt-in rather than in the recommended recipe.

## How REA was used

REA's product surface is aimed at binaries, apps and websites, so the applicable
part of the toolkit here is its provenance and evidence machinery rather than the
binary analyzers. Commands actually run in this repository:

| Command                                                                                                     | Purpose                                                        | Outcome                                                                                                                                                      |
| ----------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `rea import-reference-source /tmp/nanochat --detail summary`                                                | Import the upstream tree as authenticated historical reference | Manifest `hsm_9c72787b17000bee602b7df32a1fcbb396435b2733941dcbfeb8e2462a4bf3c5`, 62 entries / 53 hashed files, `graph_sha256 6d4672bf…`, git head `92d63d4e` |
| `rea inspect-artifact <upstream .py>`                                                                       | Attempt artifact inspection on the reference sources           | Refused as `unsupported_target` / `unsupported binary format` — correct behaviour, the tool analyzes executables, not Python source                          |
| `rea build-reconstruction-obligation-ledger`, `rea evaluate-reconstruction-coverage`, `rea evidence-export` | Check whether the reconstruction ledger workflow applies       | These expect an inline Evidence workflow JSON for a binary/app reconstruction; out of scope for a source-to-source port, not forced                          |

The import output is retained verbatim as `nanochat-reference.json`, and the three
files this patch is derived from were hashed separately so a reader can re-verify the
exact bytes the claims come from:

| Upstream file           | SHA-256                                                            |
| ----------------------- | ------------------------------------------------------------------ |
| `nanochat/gpt.py`       | `8cdedc2e418b9d4dc45884e07f59904fcdec066bb3d76664b2adf2d415f704e3` |
| `nanochat/optim.py`     | `7c9b714c6f76e3a9d50fc530044b2767d0cd89391237e609548f1cd730afed8f` |
| `scripts/base_train.py` | `87395b8078491d5088e7e8100866162b494638097215759b46d8ceb5d2f0fdcc` |

## Why nanochat

The target model is a tiny, pure-NumPy decoder (RoPE, GQA, RMSNorm/SwiGLU already
present) that trains on a Raspberry Pi. The useful reference is therefore a _small,
dense, from-scratch_ transformer with a published, battle-tested training recipe,
not a multi-billion-parameter checkpoint. nanochat qualifies: it trains a full
GPT-class model from scratch in a few hours, its README reports the resulting
capability numbers, and every choice in `gpt.py` / `optim.py` / `base_train.py` is
explicit enough to re-implement without PyTorch. nanoGPT, modded-nanogpt (which
nanochat's optimizer is adapted from) and Qwen-style QK-norm were used as
cross-checks in the same reading pass.

## Recovered mechanisms and where they landed

| Mechanism                                                                                                                                                                                                                        | Upstream evidence                                        | Ported as                                                                                           | Where                     |
| -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------- | --------------------------------------------------------------------------------------------------- | ------------------------- |
| QK-norm: per-head RMS on `q`/`k`, then `×1.2` "sharper attention"                                                                                                                                                                | `gpt.py:102-104`                                         | `normalize(t, scale)` + forward/backward insertion after RoPE, mirrored in `Engine.logits`          | `tiny.py`                 |
| Squared-ReLU MLP (`relu(x).square()`) replaces gated/tanh                                                                                                                                                                        | `gpt.py:131-141`                                         | `hidden(..., squared=True)`, `--relu2`; falls back to SwiGLU when `--modern` supplies `U`           | `tiny.py`                 |
| Embedding RMSNorm before the blocks                                                                                                                                                                                              | `gpt.py:471-473`                                         | `--embed-norm`                                                                                      | `tiny.py`                 |
| Initialization: `wte` std 0.8, `lm_head` std 0.001, uniform `1/√d` projections, **zeroed** residual writes, 0.4× first MLP layer                                                                                                 | `gpt.py:204-250`                                         | `initialize(..., scaled=True)`, `--scaled-init`                                                     | `tiny.py`                 |
| LR schedule: linear warmup, constant, linear warmdown to `final_lr_frac`                                                                                                                                                         | `base_train.py:360-370`                                  | `lr_multiplier`, `--warmdown`, `--final-lr-frac`                                                    | `tiny.py`                 |
| Decoupled weight decay with a cosine schedule to zero                                                                                                                                                                            | `base_train.py:385-386`, `optim.py:53-56`                | `decay_multiplier` + `optimizer.adamw(weight_decay=…)`, `--weight-decay`                            | `tiny.py`, `optimizer.py` |
| Muon: Nesterov momentum → row equilibration (MuonEq) → Polar Express (5 steps) → `√min(m,n)` renorm (Muon+) → factored second moment → cautious weight decay; `lr·√max(1, rows/cols)`; matrices in Muon, embedding/head in AdamW | `optim.py:102-182`, `optim.py:362-400`, `gpt.py:419-457` | `optimizer.orthogonalize`, `optimizer.muon`, `optimizer.adamw`, `optimizer.second_moment`, `--muon` | `optimizer.py`            |

Ported but deliberately **not** recommended by default: `--muon`,
`--scaled-init`, `--embed-norm` (measurements below).

## Deliberately not ported

`value_embeds` (ResFormer), `smear_gate`/`smear_lambda`, `resid_lambdas`/`x0_lambdas`,
`backout_lambda`, sliding-window `window_pattern`, vocab padding to 64, bf16 compute
casts and Flash-Attention/FA3 paths. Reasons, in order: they need extra parameters or
a KV layout the NPZ archive and `Engine` cache do not have; sliding windows do nothing
useful at context 32–64; the dtype/attention-kernel items are GPU-specific; and the
per-layer scalar schedules in nanochat are tuned for 10k+ step runs, far beyond this
model's regime. Each is a candidate follow-up, not a silent omission.

## Patch contents

`tiny-modern.patch` (+349 / −20 across 5 files):

- **`optimizer.py`** (new, 66 lines): `orthogonalize` (Polar Express), `muon`,
  `adamw`, `second_moment`. Pure NumPy, no new dependency.
- **`tiny.py`**: `normalize`/`lr_multiplier`/`decay_multiplier` helpers; QK-norm,
  squared-ReLU, embedding-norm, scaled init and residual-projection init; optimizer
  selection; architecture markers stored in the archive (`qk_norm`, `squared`,
  `embed_norm`) so `Engine`, `pi_ai.py` and the dashboard rebuild the same graph;
  horizon-aware schedules; checkpoint signature extended so a resume cannot silently
  change the recipe.
- **`test_optimizer.py`** (new, 8 tests): spectrum/Frobenius/convergence properties of
  the orthogonalization, Muon momentum and buffer shapes, determinism, decoupled decay,
  and both schedules.
- **`test_tiny.py`** (+3 tests): finite-difference gradient check of the new
  architecture flags, `Engine` cache parity, int8 round trip, scaled-init invariants,
  and Muon resume equality plus signature rejection for every changed flag.
- **`README.md`**: a "Modern training options" section with the measured table.

### Invariants the patch keeps

1. **Bit-identical legacy behaviour.** The pre-patch trees of `plain`, `modern`
   (SwiGLU) and `rope_gqa` training runs were snapshotted with `bench/parity.py` from a
   pristine `git worktree`; all three produce byte-identical arrays after the patch.
2. **Resume reproducibility.** `test_muon_resume` proves a 2-step + resume-2 run equals
   an uninterrupted 4-step run under Muon, cosine decay and warmdown.
3. **Archive compatibility.** Old NPZs without markers load with the old graph; new
   markers survive `--int8` quantization, `Engine.generate`, `pi_ai.py complete` and
   `pi_ai.py benchmark` (checked end-to-end).

### One API detail that needed a decision

Schedules need an end point. Taking "fraction of this invocation" would make every
resume restretch the decay and break the repository's existing guarantee that resumed
training reproduces uninterrupted training. So `train(..., horizon=None)` defaults to
the steps of the invocation, is **stored in the checkpoint**, and a resume inherits it
without being restretched. Passing `--horizon` explicitly lets an interrupted run be
matched against a single uninterrupted run. Checkpoints written before this patch have
no `horizon` and keep working.

## Measurements

Setup: 2 vCPU Xeon 2.60 GHz, Python 3.11.2, NumPy 2.4.6, no BLAS threading tuning
(`OPENBLAS_NUM_THREADS` left at default). Training text is built from the
repository's own ASCII Python sources (20k-character crops, held-out tail excluded
from training); validation is the untouched tail, filtered to known characters.
Configurations differ only in the listed flags; every configuration runs the same
code path in one process per run (`bench/run.py`), so timing includes model init and
excludes evaluation. "Lean" = `--qk-norm --relu2 --warmdown .8 --weight-decay .1`.

### Headline: tuned baseline vs tuned patch

| Setting                                        | Baseline (best LR) | Patch (best LR)     | Δ loss | Train s   |
| ---------------------------------------------- | ------------------ | ------------------- | ------ | --------- |
| width 64, 2 layers, ctx 64, 800 steps, 3 crops | 2.6604 @ `.003`    | **2.4366** @ `.006` | −8.4%  | 2.3 → 2.7 |
| width 64, 2 layers, 1600 steps, 3 crops        | 2.5932 @ `.003`    | **2.3466** @ `.006` | −9.5%  | 4.9 → 5.3 |
| dialogue/chat mode, 1200 steps, 5 splits       | 2.6308 @ `.0015`   | **2.4132** @ `.004` | −8.3%  | 3.6 → 3.9 |
| width 128, 3 layers, 8 heads, 800 steps        | 2.6285 @ `.0015`   | **2.3354** @ `.003` | −11.2% | 5.8 → 8.2 |
| width 32, 1 layer, ctx 32, 800 steps           | 2.7994 @ `.003`    | **2.7109** @ `.006` | −3.2%  | 0.6 → 0.7 |

Baselines were LR-tuned, not the README default: plain Adam degrades monotonically
past `≈.003` (at width 64: 2.66 @ `.003`, 2.74 @ `.004`, 2.85 @ `.006`, 3.01 @ `.008`,
3.19 @ `.01`, 3.89 @ `.02`), while the patch tolerates and prefers `.004–.006`.

### Which ingredient matters (ablation, lr .01, width 64, 3 crops)

| Variant                                                                   | Loss   | Δ vs full                |
| ------------------------------------------------------------------------- | ------ | ------------------------ |
| full (`scaled_init + qk_norm + relu2 + embed_norm + warmdown .6 + wd .1`) | 2.5070 | —                        |
| − QK-norm                                                                 | 2.6958 | +0.189                   |
| − warmdown                                                                | 2.7913 | +0.284                   |
| − relu²                                                                   | 2.5615 | +0.054                   |
| − weight decay                                                            | 2.5229 | +0.016                   |
| − embedding norm                                                          | 2.5122 | +0.005                   |
| − scaled init                                                             | 2.4759 | −0.031 (helps to remove) |

Warmdown and QK-norm carry most of the gain. Warmdown fraction: `.4 → 2.531`,
`.6 → 2.507`, `.8 → 2.492`; floor `final_lr_frac .2` is worse (2.545). Weight decay
`.05 / .1 / .2 → 2.517 / 2.507 / 2.498`, i.e. a wide, shallow optimum.

### Muon: ported, measured, and left opt-in

| Setting                                                    | Loss            | Train s |
| ---------------------------------------------------------- | --------------- | ------- |
| lean AdamW, lr .006, 800 steps (w64)                       | **2.4366**      | 2.7     |
| Muon full recipe, lr .02, 800 steps (w64)                  | 2.4825          | 7.4     |
| Muon full recipe, lr .02, 267 steps — **equal wall clock** | 2.6919          | 2.5     |
| lean AdamW, lr .01, 267 steps — equal wall clock           | 2.6969          | 0.9     |
| lean AdamW @128/3L                                         | **2.3354**      | 8.2     |
| Muon full @128/3L, lr .01 / .02                            | 2.3878 / 2.3937 | 38 / 41 |

Muon is roughly a wash at equal wall clock and 2.8–5× slower at equal steps in this
pure-NumPy regime, and it did not pull ahead at width 128 where its larger matrices
should favour it. Its learning rate is also brittle above `.02` (lr `.05` diverges,
7.5 mean loss). It stays in the patch because it is a faithful, tested port that a
reader can enable or benchmark on other hardware — not because it won here.

### Noise

Within-configuration spread across crops is 0.01–0.12 loss (sd column in
`bench/sweep*.json`); the reported gaps of 0.15–0.30 are several times that. The
width-32 row is the weakest claim: only −0.09 loss with sd 0.02, hence "3%" not a
percentage-point headline. No GPU, no larger corpus, and no downstream chat-accuracy
evaluation were run — the numbers are held-out cross-entropy only.

### Larger corpus: width 128, 3 layers, three seeds

This is a different regime from the 15k–375k-parameter numbers above: about 0.4 million parameters, a 237-symbol vocabulary, Python source and project documentation, and under a quarter of an epoch. Compare runs only with each other.

Corpus: Python standard-library sources plus this repository's documentation, built by `experiments/ai-model-patch/bench/corpus_large.py`. Training has 11.17 million characters in 751 shards; held-out has 0.82 million characters in 76 shards. The split is decided per file by a hash of its path. This is not a deduplication: one held-out file is byte-identical to a training file (`stdlib/lib2to3/fixes/__init__.py` matches `stdlib/test/__init__.py`), and about 12% of sampled 40-character held-out strings occur verbatim in training. The novel-window figures below exist to measure that overlap. The vocabulary has 237 symbols. Model: width 128, 3 layers, 8 heads, context 64, RoPE, 404,736 parameters. Each run takes 40,000 steps of one 64-character window, so 2.56 million characters are seen, about 0.23 of an epoch. Three seeds per row, mean ± standard deviation.

| Recipe | Learning rate | Held-out loss, all windows | Held-out loss, novel windows |
| --- | --- | --- | --- |
| plain (rope, clip, warmup) | .003 (set in advance) | 2.466 ± 0.087 | 2.541 ± 0.088 |
| lean (plain + `--qk-norm --relu2 --warmdown .8 --weight-decay .1`) | .006 (set in advance) | 1.467 ± 0.004 | 1.586 ± 0.005 |
| plain | .0015 (picked on validation) | 1.793 ± 0.017 | 1.902 ± 0.016 |
| lean | .003 (picked on validation) | 1.407 ± 0.010 | 1.526 ± 0.011 |

Lean is 40.5% lower than plain at the rates set in advance, and 21.6% lower when each recipe uses its better rate. Novel windows are held-out windows with no 32-character piece (sampled every 16 characters) found in training; 23% of held-out windows do contain such a piece (shared boilerplate and near-copies of code). The novel-window figures are the stricter ones and should be the ones compared. A wider point (width 192, 865,152 parameters, one seed) gives lean 1.388 at .003 and plain 2.055 at .0015. Plain got worse at the larger width; its learning rate was not retuned for it.

**What this does and does not show.** These are character-level cross-entropies on Python source and project documentation. They are a different regime from the 15k–375k-parameter numbers earlier in this README: this model is larger (about 0.4 million parameters), the vocabulary is larger (237 symbols), the text is code and documentation, and the run sees a fraction of an epoch. Losses are not comparable with the earlier tables or across vocabularies. They do not measure chat quality, factual knowledge, or STEM, writing or coding accuracy. The learning rates for the two "picked" rows were chosen by looking at validation loss on one seed each, so those rows are optimistic for both recipes. Plain's final loss also wanders by about ±0.1 over the last few thousand steps because it never decays its rate, so its three-seed spread is wider.

Raw records for every run, the summary tables and training logs are in `experiments/ai-model-patch/bench/scale/`. Two earlier records from a scoring method that counted held-out text which also appeared in training, and validated on a prefix only, are kept in `bench/superseded/` for transparency. Do not cite them.

Commands and the raw records: `bench/COMMANDS.md` and `bench/scale/`.

## Reproducing

```sh
python -m venv .venv && . .venv/bin/activate && pip install 'numpy<2'   # 2.x also works
git clone https://github.com/ahardkore/ai-model- && cd ai-model-
git apply /path/to/tiny-modern.patch
python -m unittest test_tiny test_optimizer          # 21 tests, 2 skipped without grove.so

# baseline vs patch on the repository's own sources
python bench/run.py --root . --steps 800 --lr .003
python bench/run.py --root . --steps 800 --lr .006 \
  --kw '{"qk_norm":true,"relu2":true,"warmdown":0.8,"weight_decay":0.1}'

# the documented one-liner, on the shipped example corpus
python tiny.py example.txt tuned.npz --qk-norm --relu2 --warmdown .8 --weight-decay .1 --learning-rate .006
python pi_ai.py complete 'User: Hello' --model tuned.npz
```

The benchmark harness lives in `bench/` (`corpus.py` builds the ASCII corpus from the
repository sources, `run.py` runs one configuration, `sweep2.py` runs a config list,
`parity.py` snapshots legacy training paths for the bit-identical check). Raw records
for every run quoted above are in `bench/sweep{A,B,C,D,F,G}.json`.

## Limitations and what would change the conclusion

- Single machine, 2 vCPUs, NumPy BLAS; a Pi will be slower and could reorder the
  Muon-versus-AdamW wall-clock tie.
- Char-level loss on repository source text and on `foundation.py` dialogues, not on
  the model's real deployment prompts.
- 800–1600 steps on 15k–375k-parameter models (width 32/1 layer to 128/3 layers);
  nanochat's recipe is tuned for runs three orders of magnitude longer, so "ported
  faithfully" is not "optimal here".
- `--scaled-init`'s zeroed residual writes and `--embed-norm` are neutral-to-negative
  at these sizes; they may pay off with far more steps or much deeper stacks.
