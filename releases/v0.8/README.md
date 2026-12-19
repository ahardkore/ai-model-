# Grove Knowledge v0.8 · 2026-12-18

**50 packs, 439,600 indexed records, 338,392 distinct normalized labels** on this build. The labels are not disambiguated entities. Records include references, synonyms, question/answer pairs and API indexes, not 439,600 independently verified facts. SQLite file: 285,822,976 bytes on the build host. See [coverage, limits and credits](../../packs/README.md), [manifest](../../packs/catalog.json), [raw snapshot digests](sources.json), [installed inventory and benchmarks](evaluation.json) and [Choice results](choice.json).

## Phase map

- 113–116: shared SQLite/FTS5 store; JSON, JSONL, CSV, XML; mandatory source, license and version metadata, SHA-256; Unicode, whitespace and case normalization with per-pack, per-reference deduplication.
- 117–120: labeled edges across sources, one-hop lexical semantics via WordNet (not dense embeddings), BM25, modular compressed packs, dashboard management. A lookup can display up to four claims and merges citations for identical claims. Data refresh replaces changed packs transactionally, not a live upstream sync.
- 121–128: English definitions, Wikidata country identifiers, Wikipedia climate collection, maths, constants, electronics, programming, anatomy, chemistry and materials. **Partial coverage**: not a wholesale import of every upstream project. Some recommendations are represented only by a software symbol or file index. The separate v0.7 calculators remain available.
- 129–133: cited training examples, bounded extractive multi-source answers, text differences, forward graph traversal (max 6 hops, 8 retained paths), incremental pack installs. No automatic adjudication of disputes or general multi-hop language reasoning.
- 134–136: separate native Facts and NumPy Choice experiments, external reference and development checks, local distribution. No base chat model replacement, public release upload, hardware performance claim or new behavior gates.

## Results and interpretation

| Check | Result | What was measured |
|---|---:|---|
| Country capitals | 172/238 (72.3%) | Top answer from strict pack lookup vs nonempty `samayo/country-json` references (Samson Daniel, MIT); 221 found. Alternative names, translated names and outdated reference values count as misses. Not independent underlying facts. |
| NQ-Open dev | 190/1,000 (19.0%) | First 1,000 after exact normalized train-question exclusion (0 excluded). 994 attempts. Top similar question's first answer vs any reference. Not generation or Google search. |
| HotpotQA | 9/100 (9%) | Yang et al. 2018, [official 100-example dev display sample](https://github.com/hotpotqa/hotpotqa.github.io/blob/master/js/camera_ready_nd8_dev_sample100.json), CC BY-SA 4.0. Extract v0.6 given both supporting passages, no distractors. **Evaluation only**, not stored in packs. |
| Facts v0.8 | 24/24, 20/24, 0/94 | 1,600 steps on first 24 symbol prompts; native exact training recall, same prompts prefixed “What is the ”, then unseen elements. Very limited transfer. |
| Choice v0.8 | 683/2,575 (26.5%) | Development questions pooled, expected uniform random ~583/2,575 (22.6%). ARC-Challenge 87/297, ARC-Easy 150/569, OpenBookQA 172/488, CommonsenseQA 274/1,221. |

First three checks compare lowercased word sequences and ignore punctuation. The reports are component tests, **not** one overall assistant score or official leaderboard metrics. Development sets are not blind tests. Host x86-64 medians for warmed database queries, excluding startup and UI, are in `evaluation.json`; no Pi or GPU was used. The Facts model is for testing, not normal conversation. Choice uses a 16-unit tanh ranker with hashed question/option interactions. It does not search the knowledge base. Three epochs on 18,068 train items, no development fit, 15 repeated tokenized question stems removed from development. Aliases and near duplicates may remain.

Choice sources: Clark et al. ARC (AI2 Reasoning Challenge), Mihaylov et al. OpenBookQA via Khashabi et al. [AllenAI UnifiedQA IR10V8](https://github.com/allenai/unifiedqa/tree/master/files/arc-with-ir) (question/choice/key only; no retrieved paragraphs); Talmor et al. CommonsenseQA via [NLP-CommonsenseQA](https://github.com/gauravkr93/NLP-CommonsenseQA/tree/master/CommonsenseQA/data/CommonsenseQA). Raw examples not redistributed. NQ-Open credits in pack notes. SQuAD 1.1 and GSM8K remain integrated via the [v0.6 reader](../v0.6/README.md) and [v0.7 arithmetic program ranker](../v0.7/README.md), not imported as dev/test lookup answers.

## Reproduction from the repository root

Run `sh install.sh` first. To evaluate without refetching any large upstream archives, only the three reference files are required. Use an empty scratch directory. Raw files are not tracked. `fetch08.py` checks exact digests; moving upstream branches and API directory responses can change or be rate limited. A mismatch needs the matching historical snapshot or a reviewed manifest update, not silent replacement. Ordinary pack installation is fully offline after software setup.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
.venv/bin/python packs08.py install
.venv/bin/python fetch08.py /tmp/grove08 capitals nqdev hotdev
.venv/bin/python evaluate08.py /tmp/grove08
.venv/bin/python fetch08.py /tmp/grove08 qa2.zip cqtrain cqvalid
.venv/bin/python train08.py /tmp/grove08  # overwrites Choice NPZ; restart dashboard
.venv/bin/python packs08.py train elements --limit 24 --steps 1600 --file /tmp/new-facts
```

Maintainer-only pack rebuild: Python 3.11, install `PyYAML==6.0.5 libzim==4.1.0 scipy==1.15.3 astropy==6.1.7 CoolProp==8.1.0 mpmath==1.3.0` alongside the regular v0.7 dependencies. Use `fetch08.py /tmp/grove08` with no names to populate all inputs, then `build08.py /tmp/grove08 /tmp/rebuilt-packs`. Compare `catalog.json` and review notices before replacing any bundled packs. This is a workstation job; dictionary conversion loads a YAML file at a time. All 130 raw input hashes were verified locally and a second conversion reproduced the bundled manifest. The additional HPO source is compressed losslessly. Install only selected packs on storage-limited devices.
