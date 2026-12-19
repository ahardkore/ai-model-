# Grove 0.9 accuracy experiments · 2026-12-18

This is an incremental release of task models and training tooling, **not a trained replacement general-purpose Grove language model**. Defaults changed for `/choose`, `/extract`, `/findanswer`, `/related`. `/choose` uses the optional Qwen backend only when explicitly selected. No remote inference. Four additional compressed NPZs total about 8.6 MiB. The extracted weights and software licenses are separate from any model you train.

## Paired evaluation

[benchmark.json](benchmark.json) records exact counts, changes in both directions and data/model digests. All 10,000 rows compare the same inputs against previous components without using ground truth as model input. These are held-out *component* measurements, not one conversation score, a blind leaderboard submission or a test of the full router. Prior exposure of a third-party pretrained embedding model cannot be ruled out.

| Dataset | Rows | Previous | New | Fixed / regressed |
|---|---:|---:|---:|---:|
| ARC Challenge test | 1,161 | 353 | 371 | 229 / 211 |
| ARC Easy test | 2,362 | 696 | 879 | 574 / 391 |
| OpenBookQA test | 474 | 173 | 193 | 112 / 92 |
| NQ-Open dev after the first 1,000 | 2,610 | 475 | 527 | 77 / 25 |
| SQuAD 1.1 dev, supplied gold passage | 3,393 | 1,260 | 1,425 | 381 / 216 |

- Multiple choice: accuracy by option index. No supplied retrieval paragraphs. Excluded 51 repeated normalized stems across train/dev or earlier test items. Training audit found 44 duplicate stem/option-set records, including one inconsistent target; retained the first. Fit 17,024 examples with 1,000 training-source items for early selection, not the public development splits. The MLP consumes question/answer cosine scores, word alignments, option statistics and relative features. On the previously reported 2,575 development questions, Choice improved from 683 to 974 correct. [Development, cosine baseline and loss history](choice.json).
- NQ: top similar **training** question's answer, normalized word match against any reference. Same 40 lexical candidates as before, now reranked with semantic sentence, token alignment and lexical features. Excludes exact normalized training matches. Not open-domain generative QA. Same previous 1,000: 190 → 211.
- Extract: SQuAD normalization, best exact match and token F1 over references. New sample excludes previous 1,000 IDs and their passages, shuffled seed 909, one per normalized question. F1 47.28 → 53.08%. Same earlier 1,000: 363 → 403 exact. Training: 24,000 shuffled training examples, 4 rounds of 6,000, four passes per round. Semantic features augment v0.6 boundaries. Retrieval of the correct book or paragraph is **not** scored here.
- The fresh differences are net gains, not uniform ones: 1,373 wrong-to-right, 935 right-to-wrong. No claim of statistical significance per task. Additional development and pilot results are not counted in the 10,000.
- [Qwen comparison](compare.json): 25 seeded development examples from each of four datasets, comparing constrained next-token A/B/… logits, not chain-of-thought generation. Qwen 42/100, old Choice 36/100, new Choice 35/100. This small balanced slice does **not** reproduce the distribution or ordering of the full development set. Host median 422 ms for one Qwen choice, not full text generation. Do not infer broad superiority. Qwen also produced factually incorrect free text in smoke tests.
- [Arithmetic](arithmetic.json): the separate `/program` experiment transfers expression trees from 2,591 GSM8K training questions to new quantities. Rational arithmetic with suggestions ranked by embedding similarity and integer/positive priors. On 1,319 public test rows, 53 → 69 exact, including 36 → 51 on the previously measured first 1,000. However it attempted 1,283, so precision among attempts was only 5.4%. It gets even simple examples wrong. **Not the default**: symbolic routes and `/word` are unchanged. Never treat a correct evaluation of an inferred expression as proof that the interpretation is correct.

## Original-model path

`pretrain09.py` supports next-token corpus training, chat continuation with assistant-only loss, epoch checkpoints, CPU/GPU, optional BF16 and torchrun DDP. Existing Grove attention uses RoPE, GQA, PyTorch scaled dot-product attention, an RMS-normalized layer input, a SiLU-gated feed-forward block, and tied embeddings here. It is not a new architecture trained at production scale. `base25`, `base60`, `base125`, `base350`, `base750`, `base1500` are **configuration targets**, not shipped weights. Tokenizer and layer dimensions determine actual parameters. Model context limits 2,048 or 4,096 do not establish useful long-context accuracy.

[Tokenizer audit](tokenizer.json): in one small CPU run on 2,154 validation bytes, frequency-based fitting was faster but slightly less compact (891 vs 871 tokens). The heap encoder exactly reproduced the reference merge outputs for each respective vocabulary. [Pilot](pilot.json): 25,953,792 parameters, tied, 128-token blocks, 120 sampled WordNet descriptions, only 3,508 training targets per epoch. Validation loss fell from 6.894 to 6.857. [Chat continuation](continuation.json) exercised masked training on the same subject split. Both native exports loaded and generated incoherent text, so they are not shipped. [Two-process Gloo run](ddp.json) tested CPU distribution at Nano scale, not multi-GPU training. No CUDA device or Raspberry Pi was available.

```sh
# Workstation: Python 3.11, regular Grove setup plus PyTorch (tested 2.6.0)
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
P=.venv/bin/python
$P corpus09.py /tmp/base09 wordnet --limit 120
$P audit09.py /tmp/base09
$P pretrain09.py /tmp/base09/train.txt /tmp/base09/valid.txt /tmp/pilot --preset base25 --batch 4 --length 128 --merges 512 --epochs 2 --lr .0001
$P pretrain09.py /tmp/base09/train.jsonl /tmp/base09/valid.jsonl /tmp/chat --preset base25 --chat --base /tmp/pilot/state.pt --length 128 --lr .00005
$P -m torch.distributed.run --standalone --nproc_per_node=2 pretrain09.py /tmp/base09/train.txt /tmp/base09/valid.txt /tmp/ddp --preset nano --batch 4 --length 64 --merges 128 --threads 1
```

Use fresh directories. `--resume` with identical arguments continues from the last completed epoch. `--base` starts from a final checkpoint, not the best validation export. The trainer takes UTF-8 lines or paired chat JSONL; corpus preparation uses deterministic reservoirs, normalized body deduplication and subject-hash splits. Ensure separate train/validation data when supplying your own. Large presets need substantial memory, including optimizer and checkpoint space. Not appropriate for training on a Pi.

## Reproducing task benchmarks

See [v0.8 inputs and licenses](../v0.8/README.md), [SQuAD acquisition and checksums](../v0.6/README.md), [GSM8K](../v0.7/README.md). With a fresh Python process per script, root working directory and the NQ pack installed:

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
P=.venv/bin/python
$P fetch08.py /tmp/input09 qa2.zip cqtrain cqvalid nqdev
# Evaluation uses the shipped NPZs. Supply the original SQuAD dev file.
$P benchmark09.py /tmp/input09 /tmp/dev-v1.1.json
# Optional Qwen backend per main README
$P compare09.py /tmp/input09 25
# Optional retraining below replaces local NPZ files. Restart the dashboard afterward.
curl -fsSL https://registry.npmjs.org/@yarflam/potion-base-8m/-/potion-base-8m-1.0.4.tgz -o /tmp/pot.tgz
$P train09.py /tmp/input09 /tmp/pot.tgz
$P reader09.py /tmp/train-v1.1.json
$P arithmetic09.py /tmp/grade-train.jsonl /tmp/grade.jsonl
```

The optional Qwen3-0.6B Q4_K_M is by Qwen/Unsloth via TriPilot, Apache 2.0 ([NOTICE](NOTICE), [license](../../packs/notices/apache.txt), [source, revisions and hashes](qwen.json)). `fetch09.py` reads only data files, verifies fragment and combined digests and installs a 396,705,472-byte GGUF ignored by Git. Pin `llama-cpp-python==0.3.16` for this backend; the label scorer reads native logits through its low-level binding. No model is silently downloaded.

Grove-Potion is a row-wise INT8 conversion of [MinishLab potion-base-8M](https://huggingface.co/minishlab/potion-base-8M) via @yarflam/potion-base-8m 1.0.4 (data only), 29,528 × 256, custom approximation to WordPiece. See [Model2Vec](https://github.com/MinishLab/model2vec), [MIT notice](Model2Vec-LICENSE.txt), [paper](https://arxiv.org/abs/2411.01001). Source SHA-256 checked in `train09.py`. SQuAD-derived Extract weights and corresponding results: Rajpurkar et al., [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). NQ-derived results: Kwiatkowski et al., Lee et al., [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/). GSM8K: OpenAI [MIT notice](GSM8K-LICENSE.txt). Choice inputs and authors as in v0.8; no raw question sets bundled.

## Roadmap status

137–144: initial audit, matched evaluations and one pretrained language model, not a full family sweep. 145–152: extended the existing architecture and training pipeline; CPU-tested. 153–160: small pretraining/continuation pilot and trained reader, not a full language corpus, distillation campaign or conversational foundation. 161–168: embeddings, reranking, science choices, arithmetic prototype; robust multi-document reasoning, deduction and generation remain open. 169–176: paired error measurement, no automated continual-learning or retention claims. 177–184: existing native quantizers exercised and 10,000-case study completed; adaptive deployment, ARM performance and physical Pi validation remain open.
