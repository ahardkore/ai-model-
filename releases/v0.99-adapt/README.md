# Evidence reader: adapted answer selection

Select the **Evidence reader** profile. The book reader runs locally, independent
of the selected generator. Use a blank line between paragraphs. For a pasted
passage, the dashboard sends this normal chat format:

```
Passage: The exhibition opened in Lisbon. The museum moved to Stockholm in 1994.
Question: Where did the museum move?
```

Otherwise ask a short question about books in the current session. `/indexbooks`
adds optional dense retrieval. Reindex after new imports. The extracted phrase
and its quotation must occur in the selected source. It can still be the wrong
answer, especially for an unanswerable question. Saved corrections take priority.
No extract or missing reader weights falls through to the existing assistant.
This profile does not use the experimental open-domain pilot. It did worse on
history (7/48 vs Reference QA 8/48). Default and Reference QA remain available.

## Environment

Use the [MobileBERT setup](../v0.20/README.md), [MiniLM setup](../v0.93/README.md)
and [cross-encoder setup](../v0.98/README.md). The new NPZ is bundled, as are
the existing ranker and verifier. Only training needs scikit-learn. For the full
configuration run `python fetch20.py`, `python semantic41.py` and `python cross74.py`
with their dependencies installed. Without optional indexes/reranking the reader
uses lexical results and does not show the indexed confidence bands. Do not
interpret a stronger match as calibrated probability. The reader never drops
an answer because of its band. Dashboard HTTP size limits still apply.

## Reproduction

Use the SHA-checked SQuAD 1.1 files and history JSON downloaded as described in
[foundation](../v0.99-foundation/README.md). SQuAD: Rajpurkar et al., Wikipedia
contributors, CC BY-SA 4.0. No raw evaluation data is shipped. Python 3.11,
NumPy 1.x, sklearn 1.6.1, tokenizers 0.21.4, ONNX Runtime 1.20.1, TFLite 2.14.0.

```bash
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2
# Optional retraining, replaces bundled weights
python train_adapt99.py /tmp/train100 1000
python compare_adapt99.py /tmp/dev100 0 200 given
python compare_adapt99.py /tmp/dev100 0 200 search
# Initial, non-deployed pilot
python evaluate_chat99.py /tmp/dev100 200 200 books
python evaluate_chat99.py /tmp/history100 0 48 history
# Build once in a new directory. Only the paragraph text is imported.
python library_adapt99.py /tmp/dev100 /tmp/libraryadapt99
DB=/tmp/libraryadapt99/books.db
python retrieve_adapt99.py /tmp/dev100 "$DB" 200 200
python tune_read99.py /tmp/dev100 "$DB" 200 200 > /tmp/tunemulti99
python calibrate99.py /tmp/tunemulti99
python validate_adapt99.py /tmp/dev100 "$DB" 0 200 given
for start in 0 200 400; do python validate_adapt99.py /tmp/dev100 "$DB" "$start" 200 books; done
```

## What changed and what was measured

* A 60-tree selector learns from 23,760 reader spans in 990 training groups, with
  1,691 exact positives. Its 39 features include reader logits, span boundaries,
  query overlap, and the existing verifier. No changes to base LM parameters.
  Initial 200 development questions: same-reader exact 170→174 supplied passage,
  140→144 in-memory search. The separate book pilot on questions 200:400 reached
  140/200 through chat. These are development results, not held-out tests.
* For indexed books combine paragraph BM25, MiniLM and Rank93. Rerank a short
  union with cross74 + 0.25 × Rank93. Read the top three independently. Rank by
  retrieval + 0.4 × selected span's start/end logit sum. Coefficients chosen on
  pilot questions 200:400. A separate three-feature logistic model estimates
  joint source and answer match on pilot candidates; logit ≥1.5 is labeled
  stronger. This model does not affect which answer wins.
* Validation skips all source paragraphs queried in the first 400 development
  questions and then keeps one question per remaining paragraph. Seed 1999.
  All 2,067 source paragraphs remain searchable as one book. Different validation
  slices have disjoint target paragraphs but use the same library. Reused SQuAD
  dev corpus, not blind or a test of arbitrary general knowledge. Sources count
  when the emitted quote is contained in the annotated paragraph. Joint requires
  that and normalized exact answer. Score only answer text. Count missing as wrong.

| Distinct validation slice | Top paragraph only | Three paragraphs | Source | Joint |
|---|---:|---:|---:|---:|
| 0:200 |145|149|173|146|
| 200:400 |150|163|184|162|
| 400:600 |158|162|188|161|
| Total |453|474|545|469|

First validation also tested pasted passages (164/200 exact). Bands added after
first validation: on the final 400, 109/111 stronger extracts had exact answers
and a matching citation, 216/287 tentative extracts were exact, two unanswered.
These questions all have answers in the library, unlike unrestricted chat.

`frozen.sha256` covers the selector. `validation.sha256` predates labels (restore
via evidence.patch, validation.patch and multiread.patch); `bands.sha256` uses
bandchat.patch before suppressing labels for non-indexed search. assistant.patch
and settings.patch restore pre-reader files for earlier audits. `current.sha256`
records the deployed version.
