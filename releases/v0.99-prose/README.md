# Supplemental Wikipedia passages

`/sources` keeps the prior three excerpts and can show a fourth from the optional local index. This is evidence search, not a replacement for generated answers. Build [v0.98](../v0.98/README.md) first. Reproduction also uses [DBpedia](../v0.99-foundation/README.md), cross74, MobileBERT, Python 3.11 and Natural Questions dev from `fetch08.py /tmp/grove08 nqdev`. All commands from repository root.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m pip install pyarrow==19.0.1
curl -fsSL -H 'Accept: application/vnd.github.raw+json' 'https://api.github.com/repos/Meghashree141/WikiLens/contents/data/enwiki_namespace_0_00003.parquet?ref=041ca5841045d96fd36f9970046e54cf8c1102ea' -o /tmp/prose.parquet
python prose99.py /tmp/prose.parquet
python check_prose99.py /tmp/grove08/nqdev 1300 100
python check_prose99.py /tmp/grove08/nqdev 1400 200
```

Wikipedia contributors, [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), revision links per excerpt. Extracted and grouped paragraphs from one WikiLens shard (25,000 records → 24,954 distinct revision links, 40,879 passages). Derived data under the same license. No raw corpus or generated 45 MiB SQLite DB shipped. Delete prose99.db to disable. Parquet is needed only at build time.

`pilot.json`: rejected automatic fallback, fresh sessions, Local tools Default, no imported packs, NQ dev rows 1200:1300. 90 searched, 28 with any normalized reference phrase in a candidate title/excerpt, 19 in the first, 2 exact first-line answers from 49 extracts vs zero baseline. Score thresholds are passage relevance, not answer confidence. To reproduce only in a disposable copy apply `patch -p0 < releases/v0.99-prose/pilot.patch` then `python validate_prose99.py /tmp/grove08/nqdev 1200 100`.

`evidence.json`: rows 1300:1400. Unrestricted merging changed top-three coverage 15 → 15 (one gain, one loss). `replication.json`: rows 1400:1600. First excerpt 34 → 34; top three 44 → 45. Preserving the prior three plus one supplemental excerpt gave 46/200. Compare by filtering the same independently scored rows, not rerunning the reader. The first evaluation predates the extra displayed metric. Counts are normalized reference substring presence in titles and excerpts, not entailment, independent generalization or answer accuracy. NQ dev was previously used in Grove. No generator changes.
