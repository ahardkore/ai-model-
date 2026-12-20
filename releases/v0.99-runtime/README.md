# Qwen3-0.6B inference and precision audit

Diagnostics only, not registered in chat. No checkpoint or raw benchmark redistributed.
Python 3.11, numpy 1.x, llama-cpp-python 0.3.16, tokenizers 0.21.4, gguf 0.17.1.
Get the [TruthfulQA file](../v0.99-parity/README.md) as `/tmp/truth99`. The BF16
mirror is [lsb/Qwen3-0.6B](https://github.com/lsb/Qwen3-0.6B/tree/3ac0686809782ad0c14e2ae9bd8f132c317473d7).
Use only the tokenizer and data files, not repository scripts. Example bash from repo root:

```
python fetch09.py
python fetch08.py /tmp/grove08 qa2.zip
mkdir -p /tmp/bf99
curl -fsSL https://codeload.github.com/lsb/Qwen3-0.6B/tar.gz/3ac0686809782ad0c14e2ae9bd8f132c317473d7 | tar xz -C /tmp/bf99 --strip-components=1 --wildcards '*/model.safetensors.part.*' '*/tokenizer.json'
cat /tmp/bf99/model.safetensors.part.{00..71} > /tmp/bf99/model.safetensors
export OPENBLAS_NUM_THREADS=2
python runtime99.py /tmp/truth99 44 32
python precision99.py /tmp/bf99 /tmp/truth99 76 48
python arc_runtime99.py /tmp/grove08/qa2.zip /tmp/bf99 32
OPENBLAS_NUM_THREADS=1 python compare_likelihood99.py /tmp/truth99 44 32 small
```

The historical frozen.sha256 precedes adding the weight-provider argument; numpy.patch
restores that version. Default calculation unchanged. current.sha256 covers additions.

* `runtime99.py` compares llama.cpp and an independently implemented NumPy forward pass
  (RMSNorm, RoPE, grouped causal attention, gated MLP, tied output) on identical GGUF
  IDs, no KV cache in NumPy. gguf provides tensor decoding. Pilot 40:44 then 44:76
  from shuffled MC0. Over both presentations of 32 questions, 62/64 full-vocabulary
  top-1 matches, 62/64 A/B matches, 25/64 correct each. Mean cosine 0.9938, not
  bit parity. This checks next-token logits, not multi-step decoding or all models.
* `precision99.py`: shared NumPy float32 math, independent BF16 and Q4_K_M artifacts.
  Hash-verified BF16 arrays, tied head verified, sampled rows from all 310 tensors
  have cosine ≥0.9968. Matching architecture and strong similarity, not proof the
  exact BF16 revision produced this GGUF. Tokenizers agreed on 96 prompts. 48 new
  binary questions, Q4→BF16 original 23→22, reversed 18→19. These are dependent
  presentations, not 96 independent questions. Argmax over full vocabulary agreed 84 times.
* `arc_runtime99.py`: seed 99 sample of 32 distinct-choice four-option questions per
  ARC Challenge and Easy test split via [UnifiedQA](../v0.8/README.md); no retrieved
  context. Retains source ordering then reverses. Q4→BF16 original 41→43 across 64,
  reversed 32→36, sum of aligned label logits 42→45. Order flips 29→19. Small
  samples; this is a custom diagnostic, not official leaderboard scoring.
* `compare_likelihood99.py`: no label positions, score answer token sequences under
  the user question. Sum, mean, and differences from a generic question prior scored
  12, 14, 13 and 11 of 32, vs 14 for label scoring. Not promoted. Neither that nor
  mirrored scores (10/32 here) reliably improved this model on this sample.

In paired JSON `old` is Q4 and `new` BF16 for precision/ARC. In likelihood it means
label vs text. Comparisons cannot determine the cause of poor free-response chat.
