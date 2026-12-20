# Learned query planner

Use **Default** chat. Existing corrections, document hits, exact graph commands and specialist lookups run first. When there is no grounding, the planner can supply an answer before the generic Local tools guide or generator. Other profiles keep their ordinary routing. Explicit commands work in any profile:

```
/plan What money should I bring to Japan?
/plan Which stock exchange lists Microsoft?
/plan What currency code goes with the birthplace of the 1921 Nobel Prize in Physics winner?
/plan books Where is the firm created by the inventor of River Lens located?
```

For the last example, import a book containing: “Olive invented River Lens. Olive founded Azure Works. Azure Works is located in Lisbon.” Use `/graph relations` or `/graph books relations` for explicit alternatives. The planner suggests a relation; the quoted facts do not verify that the question was interpreted correctly.

## What is learned

`models/Grove-Planner-v0.99.npz` contains two 17-class logistic classifiers (16 goals and other). Entity linking uses longest non-overlapping aliases of the [typed graph](../v0.99-graph/README.md), exactly one mention, capitalized ticker/airport codes, up to 40 words/240 characters. Training masks the entity; no answer strings are features. One classifier uses normalized hashed token and character features alone. The other adds frozen MiniLM vectors. The built-in path planner uses a hand-defined type map, checks for ambiguity and loops and follows the predicted goal through the graph, returning one source trail per distinct result. Some unsupported qualifiers, negations and historical questions fall through. The 0.55 routing score is not a calibrated probability. Missing optional MiniLM files/dependencies select the lexical model. Model files load without Python pickles.

The separate `/plan books` mode uses MiniLM to rank descriptions of paths actually present in the current session. It searches up to three links with no repeated nodes; it tries at most 48 paths and 512 expansions, with the graph's existing 10,000-fact limit. It favors short routes and matches question types to endpoints. It follows one path, not a vote between sources. Different endpoint values can be shown together. Repeated references to the same endpoint can coalesce. The book extractor is rule based and can miss or misread facts. The cache holds embeddings of generic relation descriptions, not book text. This mode needs MiniLM; use `/graph books` otherwise. No runtime network access.

## Training and data

Python 3.11, NumPy 1.26.4, sklearn 1.6.1 for rebuilding, ONNX Runtime 1.20.1 and tokenizers 0.21.4. Follow [v0.41](../v0.41/README.md) for the pinned MiniLM export and vocabulary (`python fetch20.py`, `python semantic41.py`). WebQuestions, Berant et al. (2013), [Brmson annotations](https://github.com/brmson/dataset-factoid-webquestions/tree/668890853388010fe6ae9a5eb035a7917b88933b), 2016-05-04 revision 6688908, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Trainmodel questions with recognized entities were masked and weakly labeled using the first annotated relation path, with noisy mappings filtered. Combined with authored and expanded examples: 973 rows. No validation or test answers used for training. No raw benchmark rows bundled. The classifier weights are distributed under CC BY 4.0. Same environment retraining reproduced the NPZ checksum.

```sh
fetch() { curl -fsSL -H 'Accept: application/vnd.github.raw+json' "https://api.github.com/repos/brmson/dataset-factoid-webquestions/contents/$1.json?ref=668890853388010fe6ae9a5eb035a7917b88933b" -o "/tmp/web99$2"; }
for split in trainmodel val test; do fetch main/$split $split; done
fetch d-freebase-brp/trainmodel d-freebase-brp
export OPENBLAS_NUM_THREADS=1
python train_plan99.py /tmp
python validate_plan99.py /tmp test both
python validate_plan99.py /tmp test lex
python paraphrase99.py /tmp
# Requires the evaluation snapshots listed in v0.99-graph, not training inputs:
python transfer_plan99.py /tmp
python -m unittest test_plan99
```

## Results and scope

- `transfer.json`: 25 new phrasings, each applied to 20 sampled records from the prior graph evaluation snapshots. Masked forms checked against training text. Fresh `Assistant.ask` sessions, Local tools / Default, planner off vs on. Exact unordered first-line sets, no alias adjustments. 0 → 406/500, 439 planner routes. Company sectors 71/100, headquarters 90/100, airport-country capitals 67/100, airport currency codes 78/100, Nobel birth-country currency codes 100/100. Uses existing reference data with some shared upstream sources. Repeated forms and overlapping entities are not 500 independent language tasks.
- `phrases.json`: first run of 22 authored questions, 0 → 7 lexical or 14 semantic, plus 7/10 book questions. After resolving acronym/endpoint issues on these examples, `retest.json`: 9 and 16, 10/10 books. This is a development retest, not held-out performance. `goal_top1` also requires an executable plan, before the confidence threshold.
- `final-both.json`: all 2,032 WebQuestions test records. Planner off 0 exact answer sets, on 25, 69 planner routes. `final-lex.json`: 20 exact, 61 routes. This measures **Local tools**, not a generator. Primary scoring uses geo32.key on the first line split by semicolon. Relaxed only removes a trailing “language”; 58 of 69 semantic attempts had at least one such match, 32 complete. This is a custom diagnostic, not official WebQuestions F1. Remaining coverage is very low. `val.json` was used during development. `test-*.json` are the first pass before additional changes from the NQ/trivia and paraphrase probes; final test scores are reruns, not blind.
- In disposable copies only, apply patches via `patch -p0`: `assistant.patch` and `dashboard.patch` restore prior dispatch and help. `pilot.patch` restores the first WebQuestions planner, or `phrases.patch` plus `book.patch` restore the original paraphrase trial. Do not combine the two planner patches.
