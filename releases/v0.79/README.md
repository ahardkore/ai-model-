# Open-book multiple choice

Import a textbook into the current session. In the dashboard book panel, enter a question and 2–8 alternatives, one per line. Or use `/bookchoice Which planet is called the Red Planet? | Venus | Mars | Saturn`. `/choose` remains closed-book. No additional model installation is required for `/bookchoice`.

Search up to 24 session-scoped chunks using only question terms. Split at blank lines. Score option-specific stem overlap and adjacent words against each passage, weighted by question coverage and search rank. Show the winning related text verbatim with a book and chunk ID. Scores below 0.3 or equal leading scores fall back to v10 without a citation. This is word matching, not entailment: negation, competing mentions, synonyms, unrelated library content and misleading alternatives can cause errors.

## Reproduction

Source: Welbl, Liu and Gardner, *Crowdsourcing Multiple Choice Science Questions* (SciQ), [CSV mirror at pinned revision](https://github.com/nikhilroxtomar/RAG-with-SciQ-Dataset/tree/13676891b862a0ec39b7114efdb7cdb68739a6c6). External evaluation only. No dataset, index or newly trained weights distributed. This is a custom open-book test on the 11,679-row training-size CSV, **not** the official SciQ test split or a closed-book benchmark.

```
curl -fsSL -H 'Accept: application/vnd.github.raw+json' 'https://api.github.com/repos/nikhilroxtomar/RAG-with-SciQ-Dataset/contents/sciq_dataset.csv?ref=13676891b862a0ec39b7114efdb7cdb68739a6c6' -o /tmp/sci79
sha256sum -c releases/v0.79/frozen.sha256
OPENBLAS_NUM_THREADS=1 python compare79.py /tmp/sci79 0 500
OPENBLAS_NUM_THREADS=1 python compare79.py /tmp/sci79 500 11070
```

The harness verifies the CSV digest, excludes 109 rows with missing fields, repeated normalized questions or duplicate normalized options, randomizes options, questions and passage order (seed 79), then imports 10,473 unique nonempty support texts as one temporary TXT volume. No question-to-paragraph mapping or answer label is supplied to the selector. The library contains the source material for most questions by design. Both methods see the same shuffled choices; only the new method searches the collection. Empty support fields still count. Answers are scored by option index. No fine-tuning; previous training-corpus overlap has not been ruled out.

Pilot: 206→420/500. After the pilot, added citation offset checks and froze the evaluator and selector. Remaining 11,070: 4,466→9,293 (5,051 fixed, 224 lost), 83.95%, nominal Wilson 95% interval 83.25–84.62%. Questions can share source texts. With nonempty reference: 8,659/9,930; empty: 634/1,140. Related text shown on 9,498 questions, of which 8,741 choices were correct. 5,017 displayed paragraphs matched a complete reference exactly. 6,627 excerpts lay within the reference offsets, including fragments; 6,562 also had the correct answer. Offset matching uses the first verbatim occurrence within the cited chunk, and is not a semantic judgment. Not an independent general science or citation acceptance pass.
