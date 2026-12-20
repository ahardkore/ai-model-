# Foundation evaluation, knowledge expansion and learned support

## Usage and data

Follow [Reference QA](../v0.99-context/README.md) for the existing Coder and
[reference index](../v0.98/README.md) including cross74. The new verifier ships
as a small NumPy model. No sklearn needed for inference. From repo root:

```bash
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2
raw() { curl --retry 2 -fsSLH 'Accept: application/vnd.github.raw+json' "https://api.github.com/repos/$1" -o "$2"; }
raw 'ujjwalm9895/10_ALBERT-DistilBERT-DBpedia-Classification/contents/input/dbpedia_csv.tar.gz?ref=e07ea4a4e673c596373495f1700737e7ec573bf6' /tmp/dbp100
python expand99.py /tmp/dbp100
raw 'itmmckernan/triviaJSON/contents/history.json?ref=28bfd2da6d11a51ae805cb06c6d373cfa369cf31' /tmp/history100
python compare_expand99.py /tmp/history100
python compare_foundation99.py /tmp/history100
```

The optional atomic DBpedia 2014 index (355 MiB) contains only titles and prose
from both splits of Xiang Zhang's DBpedia Ontology Classification v2, Zhang,
Zhao & LeCun 2015, derived from Wikipedia by DBpedia contributors (Lehmann et al.
2015). Creative Commons Attribution-ShareAlike and GNU FDL; see archive readme
and https://dbpedia.org. No classification labels, raw corpora or index shipped.
630,000 new rows plus 213,796 existing, not deduplicated unique facts. Historical,
not current information. Remove dbpedia99.db to disable. /sources and Reference QA
add up to five candidates before reranking. On the 48 history prompts, normalized
answer presence in top excerpts 9→11, in pools 14→19. Actual fresh-session chat
exact generated answers excluding citations 7→8, 1 fix, no loss. 34 references
consulted, 24 scorable spans. This run predates the additional post-answer search,
which only changes the displayed evidence. It ranks literal mentions with question
term overlap; they may be unrelated or contradict the answer. Neither evidence
score controls whether an answer is returned. Earlier source snapshots can be
reconstructed with assistant.patch, sources.patch and context.patch.

## Independent model-only suite

```bash
python quality99.py /tmp/history100 coder
# Optional isolated evaluation only, needs ~7 GiB disk plus inference memory
python -m pip install py7zr==1.1.4
python fetch_phi99.py /tmp/phi99
python quality99.py /tmp/history100 phi /tmp/phi99/*.gguf
python format99.py /tmp/history100 /tmp/phi99/*.gguf
```

Python 3.11, llama-cpp-python 0.3.16, 2 threads, native GGUF chat templates,
greedy, 32 token ceiling, same short-answer instruction. [Phi-3.5 Mini Instruct
Q4_K_M mirror](https://github.com/aahrong/phi-3.5-mini-gguf/tree/5b4be356017f1c27c4604d585ce362c4d137ea2a)
verified by artifact hash, not a provenance guarantee. No new backend registered.
The candidate's suitability for deployment under the project's model requirements
is unverified. Coder setup: [v11](../v0.11/README.md).

Each run makes 74 calls: 24 triviaJSON history questions without choices, 16 seeded
multiply/subtract problems, 12 disjoint four-choice questions in both orders,
10 two-turn state updates with a fixed acknowledgment. Seed 199. No suite examples
used to train verifier. Not independent of all model pretraining. These are narrow
probes, not a conversation quality survey. First runs in coder.json and phi.json
used strict letter grading (suite.sha256; strict.patch restores that version).
Phi returned 0 valid letter-only pairs. Secondary rerun format.json accepts exact
option text with optional agreeing label: 23 option texts, one letter, 9/12 both
correct. Current suite reports strict and parsed metrics separately. Do not average
tasks. Exact uses train06 normalization; contains is weaker, F1 sum divided by total
is token F1. Coder/Phi: factual 2/24 vs 6/24, reasoning 0/16 each, state tracking
10/10 vs 9/10. 9 Phi replies reached the cap. No broad superiority claim.

## Verifier training and evaluation

```bash
raw 'rajpurkar/SQuAD-explorer/contents/dataset/train-v1.1.json' /tmp/train100
raw 'rajpurkar/SQuAD-explorer/contents/dataset/dev-v1.1.json' /tmp/dev100
# scikit-learn 1.6.1, numpy 1.x; first command rewrites the shipped NPZ
python train_verify99.py /tmp/train100
python train_verify99.py /tmp/train100 /tmp/dev100
```

SQuAD 1.1, Rajpurkar et al. 2016, CC BY-SA 4.0, https://rajpurkar.github.io/SQuAD-explorer/ .
Training forms symmetric answer swaps between questions within each passage,
excluding overlapping references. 143,028 examples, 54 lexical/context features,
120 boosted trees exported as arrays. Dev excludes identical training passages.
Both options occur in the passage, so literal presence alone gets 50%. Learned
classifier 13,436/16,900 (79.50%), AUC 0.87648, 7,387/8,450 strictly ranked correctly.
Swaps are synthetic negatives and occasionally ambiguous. This is an extractive
support estimator, not entailment, truth calibration, or base-model fine-tuning.
