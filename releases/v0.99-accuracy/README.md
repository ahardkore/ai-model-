# Accuracy-focused repository audit

Reviewed 2026-12-20. Grove's measured weakness is coverage: its Local tools profile can answer supported routes, then usually returns Guide. External repositories are most valuable when they isolate whether failures come from missing facts, retrieval, multi-hop reasoning, or generation. Benchmark questions/answers must not be used as training data for the same reported evaluation.

## Ranked fit

| Priority | Repository | What it gives Grove | Limits / decision |
|---|---|---|---|
| 1 | [AlexTMallen/adaptive-retrieval (PopQA)](https://github.com/AlexTMallen/adaptive-retrieval) | 14k entity-centric questions with Wikidata IDs, relation names, answer aliases and subject-popularity metadata. Small TSV makes per-relation coverage diagnosis practical. | Best immediate diagnostic. Official repository code is MIT; retain attribution and verify data/source terms before redistributing. Use only as evaluation, not as a training pack. The exact Popularity question split is not guaranteed contamination-free. |
| 2 | [hotpotqa/hotpot](https://github.com/hotpotqa/hotpot) | Multi-hop questions with supporting facts, distractor paragraphs and answer EM/F1; directly probes evidence chaining. | Strong next RAG benchmark. Dataset CC BY-SA 4.0; code Apache-2.0. Official data archives are hosted outside this workspace's reachable hosts, so not downloaded. |
| 3 | [google/frames-benchmark](https://huggingface.co/datasets/google/frames-benchmark) and [paper](https://arxiv.org/abs/2409.12941) | 824 end-to-end multi-hop questions, 2–15 Wikipedia pages, labeled numerical/tabular/temporal/constraint/post-processing reasoning. Reveals source recall and synthesis failures jointly. | Excellent but dataset is on Hugging Face, unavailable here, and generation scoring needs a judge or careful manual protocol. Do not compare scores from different retrieval settings. |
| 4 | [beir-cellar/beir](https://github.com/beir-cellar/beir) | Common retrieval metrics and 17 heterogeneous search datasets (e.g. NQ, HotpotQA, SciFact); isolates retriever quality from answer generation. | Useful for Recall@k/NDCG@k, not a full assistant score. Dataset licenses differ; dataset archives use external hosts. Avoid adding the whole framework to Grove's dependency set. |
| 5 | [openai/simple-evals](https://github.com/openai/simple-evals) | Reference scoring for SimpleQA's correct / incorrect / not-attempted factuality metric. | Closed-book factual recall only; no evidence retrieval or multi-hop. Code is MIT, benchmark data is fetched from an external blob; not acquired. F-score can reward guessing, so report all three outcomes. |
| 6 | [ParticleMedia/RAGTruth](https://github.com/ParticleMedia/RAGTruth) | Human-labeled unsupported/contradictory spans from grounded QA, summarization and data-to-text outputs; useful for error analysis on generated responses. | Hallucination spans are not answer keys or general factual QA accuracy. Sources include MS MARCO, Yelp and news; preserve upstream provenance and review data rights separately. No detector or mitigation is inferred from this corpus alone. |
| 7 | [facebookresearch/KILT](https://github.com/facebookresearch/KILT) | Shared provenance format for knowledge-intensive tasks. | The 34.76 GiB Wikipedia knowledge source is far too large for this repo/host; test inputs often omit answers and evaluation is challenge-based. Do not acquire the dump. |

## Executed diagnostic: PopQA, no training

The official TSV was cloned to `/tmp` only, not added to Git. Upstream revision `8172ab04794a1651488207c230286b0b3786d736`; `popQA.tsv` SHA-256 `9a5227f41bff0e4c331d4a774d946b12f95307892b58f860a9606ef356e6089b`. The reportable harness is `evaluate_popqa100.py` and accepts a user-supplied TSV plus the checksum-verified NQ training folder. It excludes exact normalized PopQA/NQ training question duplicates, uses PopQA only as question input, and compares Grove's first answer line to `possible_answers` aliases. No test answers are passed to Grove.

Fixed diagnostic run: seed 12018, 500 questions, **3 exact normalized NQ training-question overlaps removed**, Local tools / Default / current preview packs. **32/500 correct (6.4% overall); 43/500 routed to a non-Guide answer path (8.6% coverage), of which 32/43 matched an accepted answer (74.4%). 457/500 returned Guide.** Alias scoring uses normalized token-boundary containment. Top relation misses included screenwriter (76), director (62), producer (62), genre (56), author (51), composer (35); this is a clue about unsupported relation coverage, not a new test set for training. Exact duplicates were excluded; paraphrase/answer leakage may remain. PopQA is a known, possibly pretraining-exposed dataset—not a blind estimate of broad accuracy.

Reproduce on the same local state:

```sh
git clone https://github.com/AlexTMallen/adaptive-retrieval.git /tmp/adaptive-retrieval
python fetch08.py /tmp/grove08 nqtrain
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
  .venv/bin/python evaluate_popqa100.py /tmp/adaptive-retrieval/data/popQA.tsv \
  --db preview-packs.db --nq-data /tmp/grove08 --count 500 --seed 12018
```

The concrete gap is not a weak answer generator on the 43 answered cases alone; Grove's ordinary Local tools setup currently has no fallback knowledge for most entity relations. The most evidence-based improvement target is expanding licensed, source-attributed fact coverage and evaluating retrieval recall by relation, before tuning answer ranking. HotpotQA/FRAMES should be the follow-up evaluation for multi-source synthesis once official data is available. This diagnostic is one sampled 500-question slice on a pre-existing/populated database; it is not a blind benchmark, does not establish general accuracy, and has not been used to tune the system.

## Controlled retrieval-fallback pilot

A follow-up pilot connected the existing optional `blend99.prose` path as a fallback only for plain questions on **Local tools + Default**; explicit commands, other profiles and model-backed chat are untouched. Answers include a passage citation and quoted extract. If the optional reader/index dependencies are absent, it falls back without breaking the existing path. The path now requires (1) the existing retrieval relevance cutoff, (2) the selector's `stronger match` band (logit ≥1.5), and (3) the existing evidence verifier's score ≥0.5. The 1.5 band was previously evaluated on disjoint SQuAD development paragraphs (109/111 exact among stronger extracts); it is not a calibrated probability and may shift out of domain. The verifier is another model of answer-span support, not independent corroboration. No PopQA answer was used by the runtime code.

Controlled evaluation uses the same fixed sample as above (seed 12018, same exact normalized NQ-question filtering and local DB). On 100 questions the baseline made 7/100 alias matches; an unrestricted passage fallback made 21/100 but had poor precision. The more selective criteria gave 12/100 matches at 60% attempted accuracy. With the evaluation harness's currently corrected distinction between substantive answers and clarification/instruction text, the selective passage fallback yields **40/500 matches (8.0%), coverage 79/500 (15.8%), attempted accuracy 40/79 (50.6%)**. Baseline is **26/500 (5.2%), coverage 38/500 (7.6%), attempted accuracy 26/38 (68.4%)**. The earlier figures in the preceding paragraph predate the stricter attempt classification and should not be compared directly. The route is a measurable tradeoff, not a breakthrough in general factual accuracy. PopQA, possibly pretraining-exposed, is not an independent generalization test.

## Structured infobox lookup (narrow coverage, not a benchmark gain)

The WikiLens shard already used by the prose index contains structured infoboxes, which the paragraph-only index ignored. `infobox99.py` builds an optional FTS index from **117,470 named fields across 15,884 licensed pages** in the pinned 25k-page shard (`/tmp/prose.parquet`; same checked SHA as `prose99.py`). The Local tools route accepts only recognized relation-question forms, exact article-title matches, and exact infobox field labels; conflicting values cause abstention. Every returned value carries the page's CC BY-SA 4.0 revision URL. Example: a direct genre query for *A Giant Leap* is answered from that page's infobox. This index alone did not improve the fixed 500 PopQA result; the sampled entities lie largely outside this small shard. It remains a properly attributed exact lookup for pages it does contain, not general knowledge expansion.

Build after fetching the pinned WikiLens file as described in [v0.99-prose](../v0.99-prose/README.md):

```sh
python infobox99.py /tmp/prose.parquet
```

The generated `infobox99.db` is optional and ignored by Git; without it the assistant silently skips this route. Data remains under the upstream CC BY-SA 4.0 terms; do not redistribute without complying with attribution/share-alike requirements.

## Wikidata root-neighbourhood facts

A broader direct lookup now uses the pinned [Orange OpenSource KGConv](https://github.com/Orange-OpenSource/KGConv) root-neighbourhood graph. It imports **159,123 distinct subject/property/object triples over 23,510 roots**, not the corpus's generated questions, answers, or model weights. The builder verifies the input file hashes and uses Wikidata entity/property labels to create exact lookup indexes. It accepts only the supported direct relation templates, exact normalized entity aliases that resolve to one QID, and a single distinct object for the requested property. Otherwise it abstains. Answers cite subject, property and object QIDs and identify the source; Wikidata statements are CC0 and KGConv's compilation is CC BY 4.0. The downloaded source repository also includes third-party datasets; the builder does not read the bundled train/dev/test QA JSON or import their question-answer text.

Build from the pinned source checkout (the builder verifies all three input hashes):

```sh
git clone https://github.com/Orange-OpenSource/KGConv.git /tmp/KGConv
git -C /tmp/KGConv checkout b742dfe733f9d4951c00ba06f044a51cdabb7f5d
python kgconv99.py /tmp/KGConv
```

The first implementation was tested on that same sample, but its integration into the full fallback stack **reduced** results relative to the passage-only run: **42/500 matches (8.4%), coverage 82/500 (16.4%), attempted accuracy 42/82 (51.2%)**. This does not establish a net benefit. The direct lookup got three exact aliases among four attempted PopQA questions (the fourth, a media-title composer fact, was wrong); the full stack lost other correct answers to competing fallbacks. In a counterfactual harness run with both new routes disabled, results were 26/500 (5.2%), 38 attempts (7.6% coverage), 26/38 (68.4%). Routes interact, and neither the small sample nor PopQA's overlap with Wikidata establishes broad generalization. The lookup does not train on PopQA question or answer text; no safety behavior was changed. Treat this change as a prototype with a measured route-interaction regression, not a proven coverage improvement or breakthrough.

## Movie fact index (targeted coverage expansion)

Added an optional exact-title movie graph built from the `wiki_entities_kb_splitted.txt` fact file in [`d1egoprog/FastKGQA`](https://github.com/d1egoprog/FastKGQA), pinned at `c1482f7657bcfce3c18a1dc62d044c77ccd9d990`. The checked input SHA-256 is `55d00298f9c0e9c7e895c883681ab308b54ce486a10383cee39c3f6682524ed7`. The index contains **104,422 deduplicated facts for 16,409 normalized movie-title keys**, across director, screenwriter, genre, cast, release year and language relations. It imports only the graph triples, never the upstream QA questions or answers. The lookup requires an exact normalized title resolving to one source title; conflicting/ambiguous title matches and unsupported relations abstain. Multi-value cast/genre/language results are returned as an attributed list (at most eight values); singleton relations with conflicts abstain. It is routed only in Local tools / Default, after the existing travel resolver, and before the broad KGConv fact fallback.

The FastKGQA code repository is MIT licensed; its dataset README identifies the graph as a transformed WikiMovies/MovieQA knowledge base. The upstream `facebook/wiki_movies` dataset card labels that dataset CC BY 3.0. Because upstream code and data terms differ and the knowledge graph has upstream lineage, answers preserve attribution and the index stays local/ignored by Git; verify upstream data terms before redistributing the generated database.

Build the optional index from the pinned source checkout:

```sh
git clone https://github.com/d1egoprog/FastKGQA.git /tmp/FastKGQA
git -C /tmp/FastKGQA checkout c1482f7657bcfce3c18a1dc62d044c77ccd9d990
python moviefacts99.py /tmp/FastKGQA/dataset/wiki_entities/wiki_entities_kb_splitted.txt
```

Smoke checks route “Who directed Kismet?” to William Dieterle, “Who wrote Kismet?” to Edward Knoblock, and return the graph's cast list and 1944 release year. This verifies the build and route, not general answer accuracy. We have not yet measured a net gain on a separate movie-QA benchmark; PopQA answers were not used to train or tune this index. Treat this as a scoped coverage expansion pending independent evaluation.
