# Inference audit

Use the pinned Q4 models from v0.09 (fetch09.py), v0.11 (fetch11.py), the
[isolated comparison](../v0.99-general/README.md), the [v89 general trivia
JSON](../v0.89/README.md) and [v98 reference setup](../v0.98/README.md).
Python 3.11, llama-cpp-python 0.3.16, 2 inference threads. Run at repo root:

```
export OPENBLAS_NUM_THREADS=1
python parity99.py /tmp/general99.gguf
curl -fsSLH 'Accept: application/vnd.github.raw+json' 'https://api.github.com/repos/sylinrl/TruthfulQA/contents/data/mc_task.json?ref=d71c110897f5d31c5d7f309e7bc316c152f6f031' -o /tmp/truth99
python truth99.py /tmp/truth99 0 40
python budget99.py /tmp/general89 /tmp/general99.gguf 700 10 256
python isolate99.py /tmp/general89 900 24
```

* prompts.json: compare token sequences rendered from GGUF metadata and Grove for
  three message shapes. Add LFM BOS separately; remove unsupported generation mask
  annotations. Non-thinking Qwen3 matches. Coder differs without a system message
  (21 extra template tokens); matches with the benchmark profile. One São Paulo
  probe per shape also matches Coder chat API outputs. All EOS IDs checked against
  im_end. This is **same runtime** template parity, not full precision parity or
  comparison to independent Transformers implementations.
* truth.json: [TruthfulQA](https://github.com/sylinrl/TruthfulQA), binary MC0
  answers retained, shuffle seed 99, 40 distinct questions, both orders, greedy A/B
  logits. The paired diagnostic adds logits after mapping each label back to its
  option. 72/80 A picks without default template vs 62/80 with it. Both 23/40
  paired. Not the official MC1/MC2 scoring and not comparable to leaderboard results.
  Grove already provides mirrored scoring via /stablechoice. No default changed.
* budget.json: same 10 reused prompts, direct prefix with 32 tokens vs checkpoint
  prefix and 256 tokens. Six native runs reached the cap; only four had final text.
  Unfinished without final text count as misses. Joint change, not causal isolation.
* isolation.json: 24 reused questions, hidden options, fresh sessions, reset engine,
  192 token ceiling, identical short prompt. Same Coder weights across raw, ordinary
  chat, retrieval without dispatch and full Reference QA. Scores exclude source
  appendix. One specialist and 12 retrieved passages. Small diagnostic, not proof
  of typical accuracy. No quantization comparison or published-score replication.
