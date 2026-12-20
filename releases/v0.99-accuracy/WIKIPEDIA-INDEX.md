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

This is a practical GitHub-reachable seed corpus for testing Grove's retrieval pipeline. It is not suitable as a comprehensive knowledge base; benchmark it separately and expect gaps outside the represented entities. A local build returned 67,592 passages / 60,103 article titles. In an initial smoke check, the Douglas Adams page ranked fifth for the *Hitchhiker's Guide* writer query; adding a high-precision all-query-terms FTS pass ahead of the existing OR fallback moved it to rank one. Four hand-written end-to-end smoke questions then returned their expected short answers, but only two answers cited this CoDEx index; the others came from existing Simple Wikipedia / DBpedia sources. This tiny, curated check is not a benchmark or evidence of a general accuracy improvement. No PopQA examples were used.

The generated SQLite index is optional and ignored by Git. With it present, the existing reference retriever adds up to four ranked Wikipedia candidates, and only returns extracts that pass Grove's existing relevance, reader-confidence and evidence-verifier gates. Without it, behavior is unchanged.

Wikipedia article text is licensed under CC BY-SA 4.0 and GFDL, with per-page exceptions and possible non-free inclusions. This is distinct from the converter's Apache-2.0 license and WikiTeam's GPLv3-or-later code license. The native index stores a URL to the exact Wikipedia revision and its timestamp for attribution. Review Wikimedia's dump licensing information and page notices before redistributing any derived corpus.

## Validation status

The native indexer is unit-tested on synthetic XML, including concatenated bzip2 members, and on JSONL; it has also built successfully against a small old `json-wikipedia` fixture (696 eligible articles). No current full dump is available in this workspace, and no full-corpus accuracy score has been measured. A full index remains a large-data operation and its accuracy benefit must be tested on an independent, licensed benchmark before making claims.
