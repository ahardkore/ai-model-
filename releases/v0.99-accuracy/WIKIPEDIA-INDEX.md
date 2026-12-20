# Optional full-Wikipedia article index

`wikipedia99.py` can build SQLite FTS5 from either one-article-per-line JSONL produced by [`diegoceccarelli/json-wikipedia`](https://github.com/diegoceccarelli/json-wikipedia) **or directly from a current-revision MediaWiki XML dump**. The native XML path streams namespace-0 English article pages from plain XML or bzip2 input, including concatenated bzip2 members used by multistream dumps, and converts wikitext with `mwparserfromhell`. It omits redirects and pages marked with disambiguation templates, chunks text, and stores exact revision IDs and timestamps for attribution. The index is an optional retrieval source; it does not train the model or ingest benchmark QA pairs.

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

The generated SQLite index is optional and ignored by Git. With it present, the existing reference retriever adds up to four ranked Wikipedia candidates, and only returns extracts that pass Grove's existing relevance, reader-confidence and evidence-verifier gates. Without it, behavior is unchanged.

Wikipedia article text is licensed under CC BY-SA 4.0 and GFDL, with per-page exceptions and possible non-free inclusions. This is distinct from the converter's Apache-2.0 license and WikiTeam's GPLv3-or-later code license. The native index stores a URL to the exact Wikipedia revision and its timestamp for attribution. Review Wikimedia's dump licensing information and page notices before redistributing any derived corpus.

## Validation status

The native indexer is unit-tested on synthetic XML, including concatenated bzip2 members, and on JSONL; it has also built successfully against a small old `json-wikipedia` fixture (696 eligible articles). No current full dump is available in this workspace, and no full-corpus accuracy score has been measured. A full index remains a large-data operation and its accuracy benefit must be tested on an independent, licensed benchmark before making claims.
