# Disk atlas, evidence ranking and training audit

Build **locally** with `python scale99.py` (Python 3.11, Grove dependencies). No network or Hugging Face installation required. The generated 97,927,168-byte `atlas99.db` is ignored. Allow space for the old and new DBs plus SQLite temporary files. The builder validates destinations before atomic replacement. Remove that file to disable. Automatic fallback is limited to Local tools → Default; generator profiles are not overridden. Use `/graph atlas` in Local tools:

- `/graph atlas stats` lists field counts; `/graph atlas Tokyo, Japan > country > currency code` gives JPY and its path.
- `/graph atlas Q26876 > birth country > capital` or `What is the capital of the country where Steve Jobs was born?`
- `What is the population of Mills, Wyoming?` Values are archival estimates, **not current census figures**. Use a state/country after a comma or a GeoNames ID such as `geo:5832481`.

## What is counted

265,548 subject records, 1,288,982 distinct subject/field/value/target rows across 18 fields, **not** 1.29 million independent questions, newly acquired facts, or links between entities. Includes 223,424 each of latitude, longitude, country and time zone. Only country and resolved birth-country values have outgoing target IDs. Snapshot statements include inconsistent alternatives; IDs deduplicate identical facts but do not establish truth. A branched step reports alternatives explicitly, not a single claim. Automatic lookups skip multi-valued paths. Identical names across sources can still describe different people. Do not infer nationality, residence or current information from a recorded place of birth. This optional forward index complements rather than replaces `/graph` and its reverse links.

- [Wikidata](https://www.wikidata.org/) CC0 via [01fade](https://github.com/01fade/birthday-buddies/tree/ed580369dbf4a8248e4a6d97299fde2bf5815fff), previously [v0.31](../v0.31/README.md). Selected seven fields, no images. 42,428 source records, 41,874 subject IDs. Archive can contain errors even on single-valued fields.
- [GeoNames](https://www.geonames.org/) via geonamescache 3.0.0, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). New derived files: positive population values and IDs, plus 449,765 normalized ASCII alternate names (four or more characters, letters and spaces) and city IDs, same license. Alias rows are not counted as facts. Joins [travel shards](../v0.99-travel/README.md) by ID; reuses [mledoze country atlas](../v0.32/README.md) under ODbL 1.0 for country links and attributes. The combined database is locally generated, not redistributed.
- `prepare_scale99.stream` accepts a pinned local CSV, JSONL or Parquet file with optional string columns. Only CSV exercised for this release. Build-only tooling: `datasets==3.6.0 pyarrow==19.0.1 numpy<2 pandas<3 geonamescache==3.0.0`. This stage streams Wikidata; the geonamescache preparation step loads its own full city dictionary. Run from repository root:

```sh
curl -fsSL -H 'Accept: application/vnd.github.raw+json' "$(python -c 'import bio31;print(bio31.URL)')" -o /tmp/wiki100.csv
HF_DATASETS_OFFLINE=1 HF_HUB_OFFLINE=1 python prepare_scale99.py /tmp/wiki100.csv
python scale99.py
python audit_scale99.py
python -m unittest test_scale99
```

## Training math

`before.json` and `after.json`: all 720 float64 centered differences within 4.88e-9 using repeated IDs, weighted targets, two heads, stacked layers, RoPE, grouped KV and gated feedforward. Independent logaddexp cross-entropy computed from Grove logits; this checks gradients, not whether the forward architecture is correct. Fixed mutation of caller-owned float64 masks and the 69.08 clipped loss plateau (stress case 2206.95). No generator was retrained by this fix. For previous behavior apply `tiny.patch` using `patch -p0` in a disposable copy. `assistant.patch` restores prior dispatch.

## Ranking and reproduction

Use [WebQuestions files and MiniLM](../v0.99-plan/README.md) (Berant et al., CC BY 4.0), [MobileBERT](../v0.20/README.md), [reference index](../v0.98/README.md), [DBpedia](../v0.99-foundation/README.md), scikit-learn 1.6.1 and the [FiveThirtyEight reference](../v0.99-civic/README.md). No answer labels in candidate generation. Matched titles only, first matching source, up to 1,200 prose characters. Ranker uses masked prompt similarity, lexical and field features, agreement and reader scores. NumPy inference; optional lexical similarity fallback. Direct typed queries take the requested path without running the models. Unspecified questions can return a top-ranked prose span with its source when the score is nonnegative. This is a retrieval experiment, **not** a validated general reader.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2
for split in trainmodel val; do python cache_scale99.py /tmp $split /tmp/large-$split; done
python train_scale99.py /tmp train
python train_scale99.py /tmp val
python paired_scale99.py /tmp/terms99
python validate_scale99.py /tmp test
curl -fsSL -H 'Accept: application/vnd.github.raw+json' 'https://api.github.com/repos/amazon-science/mintaka/contents/data/mintaka_test.json?ref=b6146ffb41562803c45df3c028b4cdad8c09dd4d' -o /tmp/mint100
python validate_scale99.py /tmp mintaka
```

Training: 1,028 matched trainmodel prompts plus 54 constructed groups, dense and lexical views, 19,174 candidates, 264 match labels (any normalized reference, not exact sets). The refit gives synthetic examples more weight and upweights 176 initial hard negatives from training only. Initial `train.json`/`validation.json` can be reproduced by applying `rank_scale99.patch` and `train_scale99.patch` together in a copy. Validation informed feature changes. Among 755 validation questions, 279 with candidates, only 24 had any matching candidate. At logit ≥0, 0/2 → 3/5 correct; forced top selection **fell** from 20 to 15 correct. Hence explicit fields use typed lookup. Neither the refit nor a larger database demonstrates broad accuracy.

## Paired chat

Fresh sessions, Local tools, Default, no imported packs. Only the new fallback toggled. First-line exact sets after `geo32.key` normalization; unanswered questions remain in denominators. Mintaka (Sen et al., 2022, [source and license](https://github.com/amazon-science/mintaka/tree/b6146ffb41562803c45df3c028b4cdad8c09dd4d)) uses English questions and the single answer mention, not the official evaluator. No supplied entity annotations. WebQuestions was previously evaluated; Mintaka was new here. This measures local tool coverage, not other model profiles.

`normalized.json`: of 3,192 reference legislators, only 279 had a unique first+last match in the archive. Birth date questions 66 → 226 correct on those 279, 160 fixes, no losses. 160/194 new routes correct. `dates.json` is the preliminary ISO-only scoring that wrongly missed older English-format dates. Name overlap is not identity and the sources can share underlying data. Do not extrapolate to unmatched legislators.

`test.json` and `mintaka.json` are pilot paired runs. The pilot let a US town named Brazil answer questions about the country, among other false matches observed on validation. Rechecked only affected prompts after narrowing interpretation (`recheck-*.json`); no new candidate paths for these sets. WebQuestions: 25 → 32 pilot → **30/2,032** final, 24 atlas routes. Mintaka: 12 → 18 pilot → **15/4,000** final, 26 atlas routes. Together 63 wrong answers and 5 correct ones were replaced by non-answer fallbacks. This trades strict accuracy for fewer incorrect claims. The subsequent explicit `currency code` extension matches no question on either set. The low rate of correct answers means these results do not justify preempting a generator. The initial pilots used the same selection logic before the direct-field fast path (the WebQuestions process started before that optimization). To reproduce a pilot and recheck, restore `pilot.patch` in a copy, save that rank file to `/tmp/pilot.py`, run `validate_scale99.py` in the copy, and run `python recheck_scale99.py /tmp mintaka /tmp/pilot.py` or `test` in the current checkout.

## City → country → currency code

`python cities_scale99.py /tmp 2` and `3` use [OpenFlights](../v0.99-travel/README.md) `/tmp/openair99` and [datasets/country-codes](../v0.99-graph/README.md) `/tmp/codes99` for reference only. Of 6,941 normalized airport city names, 6,658 had one resolved reference country and one three-letter currency code. Each set samples 1,000 names without overlap. One fixed wording, no country supplied, first line must equal the code. The reference country is normalized using Grove's country resolver. OpenFlights often derives from OurAirports, which powers a fallback, so this is **not independent**. Repeated currencies also make a correct code weaker evidence than a correct city ID.

- Pilot set 0 (`city.patch`): 497 exact. Added agreement across namesakes and airport municipalities for code queries. With `municipality.patch` sets 0 and 1: 671 and 671. Apply only one patch in a disposable copy; rerun with the corresponding numeric argument.
- Added alternate names only when no primary city or municipality matched, requiring a single country. Sets 2 and 3: 708 and 708 exact vs 0 and 1 before atlas, no losses. **1,416/2,000 including misses**. Atlas returned 1,463, of which 1,415 matched (96.72% of atlas replies, not overall accuracy). 88/90 alias and 168/168 airport municipality replies matched. Remaining challenges include ambiguous names and multiple currencies. No Raspberry Pi timing claim.
