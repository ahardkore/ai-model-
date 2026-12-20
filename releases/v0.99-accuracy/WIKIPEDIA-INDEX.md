# Optional full-Wikipedia article index

`wikipedia99.py` can build SQLite FTS5 from one-article-per-line JSONL produced by [`diegoceccarelli/json-wikipedia`](https://github.com/diegoceccarelli/json-wikipedia), directly from a current-revision MediaWiki XML dump, or from local Parquet shards from [Answer.AI's English Wikipedia dataset](https://huggingface.co/datasets/answerdotai/enwiki). The XML path streams namespace-0 pages from plain XML or bzip2 (including concatenated bzip2 members) and converts wikitext with `mwparserfromhell`. The Parquet path streams the dataset's `articles` configuration, uses its Markdown body and exact revision ID, and preserves section headings as passage context. All formats retain article/revision attribution. The index is optional retrieval, not training, and does not ingest benchmark QA pairs.

The linked `json-wikipedia` repository is a converter, not a Wikipedia corpus, and its README says it does not support multistream dumps. The supplied WikiTeam repository is a downloader/archiver, not a full corpus either; its legacy Wikimedia downloader is Python 2.7 code and downloads from Wikimedia's dump host. These projects explain the data pipeline, but Grove does not need either one if you already have a compatible XML dump.

## Build from a current XML dump (preferred)

The full English article dump is large (about 25 GB compressed); plan disk capacity for the input plus a much larger SQLite index and staging space. Use a current-revision article dump, not revision history. Install the wikitext parser in the project's environment and index:

```sh
.venv/bin/pip install mwparserfromhell
.venv/bin/python wikipedia99.py /path/to/enwiki-pages-articles-multistream.xml.bz2 \
  --output wikipedia99.db --minimum-passages 100000
```

`wikipedia99.py` reads the dump sequentially, without needing the multistream index file or an intermediate multi-gigabyte JSON file. The builder handles one XML page at a time and batches SQLite writes; an unusually large page can still use substantial memory. Validate the dump's published checksum before building; the resulting index records its local filename, size, modification time, article count and passage count.

If you already have converted JSONL, it also accepts plain JSONL or gzip-compressed JSONL:

```sh
.venv/bin/python wikipedia99.py /path/to/enwiki-articles.json.gz \
  --output wikipedia99.db --minimum-passages 100000
```

## Build from Answer.AI Parquet shards

The `answerdotai/enwiki` English snapshot (dump dated 2026-09-01 per its dataset card) supplies 6.84M article rows and 11.18M section-aware chunk references; the combined dataset is about 12.9 GB. Grove reads the article Parquet shards directly and rechunks paragraphs itself, retaining the row's exact `revision_id` URL. Only download the `articles` configuration, not the separate `chunks` configuration. The source is transformed Wikipedia text under CC BY-SA 4.0; keep attribution and the revision links when redistributing derived passages.

Download the article Parquet files from the dataset's `articles` subset using the Hugging Face Hub tooling, then point Grove at the directory containing those `.parquet` files:

```sh
.venv/bin/pip install pyarrow huggingface_hub
# Download the articles subset from https://huggingface.co/datasets/answerdotai/enwiki
.venv/bin/python wikipedia99.py /path/to/enwiki/articles \
  --output wikipedia99.db --minimum-passages 100000
```

The Parquet reader is optional and requires `pyarrow`. It processes batches and does not load all article rows into memory. Verify dataset file paths and checksums against the published dataset manifest before indexing; this workspace has not downloaded or benchmarked the full snapshot.

## GitHub-hosted small corpus: CoDEx English extracts

For a smaller source that is actually committed in GitHub, [`tsafavi/codex`](https://github.com/tsafavi/codex) includes an English entity map and `data/entities/en/extracts.zip`. Inspection of the repository found 77,951 entity records and 60,676 page-extract text files (about 36 MB compressed), covering a useful but selective Wikidata/Wikipedia graph subset—not all Wikipedia and not full articles. The cloned repository lists an MIT license for its code; Wikipedia-derived text remains subject to Wikipedia's own licensing and attribution requirements. Its entries include article URLs but not exact revision IDs, and the published corpus is old, so the index marks citations as snapshot circa 2020 and does not imply currentness.

Clone the repository, then index it directly (the CoDEx adapter reads only the English entity metadata and extract archive):

```sh
git clone --depth 1 https://github.com/tsafavi/codex.git /path/to/codex
.venv/bin/python wikipedia99.py /path/to/codex \
  --output wikipedia99.db --minimum-passages 10000
```

This is a practical GitHub-reachable seed corpus for testing Grove's retrieval pipeline. It is not suitable as a comprehensive knowledge base; expect gaps outside represented entities. A local build returned 67,592 passages / 60,103 article titles. In an initial smoke check, the Douglas Adams page ranked fifth for the *Hitchhiker's Guide* writer query; adding a high-precision all-query-terms FTS pass ahead of the OR fallback moved it to rank one. Four hand-written end-to-end smoke questions returned expected short answers, but only two answers cited CoDEx; the others came from existing Simple Wikipedia / DBpedia sources.

A reproducible lexical retrieval diagnostic is available at `evaluate_wikipedia99.py`:

```sh
.venv/bin/python evaluate_wikipedia99.py /path/to/codex --index wikipedia99.db --limit 500 --seed 7701 --k 5
```

On the local CoDEx index, 500 deterministically sampled probes (first three distinct non-stopword terms from each article extract, excluding title terms) gave OR-only recall@5 **0.642** and MRR **0.5300**, versus hybrid AND-first/OR-fallback recall@5 **0.790** and MRR **0.6738**. At k=8, hybrid recall rose to **0.850** and MRR to **0.6829**. The production blended retriever now supplies up to eight Wikipedia candidates to its existing cross-encoder/reader reranker (previously four), with a regression test for that candidate handoff; four manual end-to-end smoke answers stayed unchanged. This source-conditioned lexical diagnostic reuses the corpus the index was built from; it is not a natural-question QA test, not independent evaluation, and does not establish a general answer-accuracy improvement. No PopQA examples or answers are used.

The generated SQLite index is optional and ignored by Git. With it present, the existing reference retriever adds up to eight ranked Wikipedia candidates, and only returns extracts that pass Grove's existing relevance, reader-confidence and evidence-verifier gates. `blend99.answer` now applies those same gates itself instead of returning any extract that merely has matching qualifiers; the gate requires relevance >= 3, reader-confidence >= 1.5, and verifier support >= 0.5. These are conservative existing thresholds, not calibrated truth probabilities. Without the optional index, behavior is unchanged.

A diagnostic run on 10 deterministically sampled original NQ-Open dev examples (seed 812; answers were evaluation-only, never training/tuning data) found that calling the low-level `blend99.prose` extractor directly produced 0 exact matches. All 10 failed at least one of the production evidence gates; routed through the same gate now used by `blend99.answer`, all 10 abstained. This is a small, expensive sample and not a QA-accuracy estimate. It does show why raw extractor output must not be treated as an accepted answer: lexical retrieval and span extraction can return unsupported answers even when the candidate text contains a matching token. No end-to-end accuracy gain is established.

Wikipedia article text is licensed under CC BY-SA 4.0 and GFDL, with per-page exceptions and possible non-free inclusions. This is distinct from the converter's Apache-2.0 license and WikiTeam's GPLv3-or-later code license. The native index stores a URL to the exact Wikipedia revision and its timestamp for attribution. Review Wikimedia's dump licensing information and page notices before redistributing any derived corpus.

## Validation status

The native indexer is unit-tested on synthetic XML, including concatenated bzip2 members, and on JSONL; it has also built successfully against a small old `json-wikipedia` fixture (696 eligible articles). No current full dump is available in this workspace, and no full-corpus accuracy score has been measured. A full index remains a large-data operation and its accuracy benefit must be tested on an independent, licensed benchmark before making claims.
