# Grove Extract v0.6 — English passage specialist

The included `models/Grove-Extract-v0.6.npz` is a NumPy word-boundary ranker, not a replacement for Grove chat weights. It uses a shared 48-unit tanh layer over a five-token context, punctuation, case, local grammar cues, sentence overlap, query type and word distance features. Two outputs learn start/end positions. The decoder maximizes their joint score minus a small length penalty over contiguous spans up to 16 tokens (including punctuation). It can select irrelevant text, even when no answer exists. No formal grammatical parser, deep contextual language model, or no-answer classifier is included.

## External reading evaluation

Source: [SQuAD 1.1](https://rajpurkar.github.io/SQuAD-explorer/), Rajpurkar, Zhang, Lopyrev and Liang (2016), [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). The [GitHub dataset](https://github.com/rajpurkar/SQuAD-explorer/tree/master/dataset) was downloaded for training and scoring, not bundled. Derived model weights and SQuAD-derived result data are shared under the same license. See `scores.json` for file digests. Scores are on a seeded **sample**, not official leaderboard scores.

Seed 86 selects 10,000 training questions, 600 practice questions on reserved articles, and 300 separate selection questions. Six epochs of Adam for the initial model, then two lower-rate epochs replaying training plus three copies of each of 392 practice misses, using the reference answers. Practice exact matches rose from 208 to 219, but validation token F1 fell from 49.10% to 48.88%. **Initial weights retained** by validation F1 before development evaluation. No claims of general forgetting prevention.

|Reader on same 1,000 random SQuAD dev questions with gold paragraph|Normalized exact|Token F1|
|---|---:|---:|
|v0.5 word selector|26/1000|7.37%|
|v0.6 selected|363/1000|48.18%|
|v0.6 review candidate|365/1000|47.98%|

Scores use best normalized match across available references (case, punctuation, articles and whitespace normalized). Token F1 is overlap, not probability of correctness. `v05.json`, `initial.json` and `review.json` contain corresponding question IDs, metrics and timing. No exact paragraph overlap between training/practice and the dev sample was allowed. All questions are designed to have an answer. Supplying a paragraph does not test book retrieval.

`library.json` groups the 790 unique sampled paragraphs into one imported TXT volume and uses the top full-text candidate. In 871 cases the retrieved passage contains a reference string (not necessarily the right evidence); 316 answers match exactly after normalization. This is a closed collection, not a general web or book benchmark. On older, raw-string diagnostics the new model got 36/64 structured questions (v0.5 Span: 64) and 7/12 mixed-position questions (v0.5 Span: 5). Both commands remain available. `profile.json` is Linux x86-64, **not Pi**; RSS includes Python and NumPy.

## Reproduce

Use the installed NumPy environment from the repo root with copies of `train-v1.1.json` and `dev-v1.1.json`. Training overwrites the local extractor and reports. Use a clean working copy if retaining an earlier run.

```sh
export OPENBLAS_NUM_THREADS=1
python train06.py /path/to/train-v1.1.json /path/to/dev-v1.1.json
python evaluate06.py /path/to/dev-v1.1.json > releases/v0.6/library.json
python profile06.py > releases/v0.6/profile.json
```
