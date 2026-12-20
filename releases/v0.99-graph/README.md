# Offline relationship graph

Use Default chat, including Local tools. This is a query engine, not a change to generator weights. The built-in graph loads on demand: 13,400 nodes (including values), 17,650 distinct directed facts, 18 relation types before reverse indexing. It is not an index of all Grove knowledge. No network or new packages are needed at runtime.

```
What is the sector of the company with ticker AAPL?
Which companies are headquartered in Cupertino, California?
What is the capital of the birth country of the winner of the 1921 Nobel Prize in Physics?
/graph relations
/graph LHR > airport country > currency code
/graph NVDA > ^ticker > headquarters
/graph Nobel Peace Prize > earliest edition > winner
/graph Marie Curie > ^winner > year
```

Use `>` for traversal, `^` for an inverse edge. `earliest RELATION` selects the lowest year across that step, including ties; each candidate needs one four-digit year. This is the first recorded year, not proof of completeness. Each returned node has one source path; coalescing equivalent endpoints can hide alternative paths. Missing branches are marked when others succeed. Queries accept 1–6 links and up to 480 characters, 256 distinct intermediate results and 12 displayed endpoints. Output dates, corporate information, geographic borders and currencies are snapshots; birth countries use modern country codes, not nationality or borders at the time. Same-name collisions and stale data remain possible.

## Using other domains

`/graph pack:SLUG relations` lists predicates from a local structured pack (see [pack documentation](../../packs/README.md) and `python packs08.py --help`). Import CSV, for example:

```csv
subject,relation,value,ref
Aura,prototype,Ray,log 1
Ray,producer,Fenn,log 2
Fenn,studio,Silo,log 3
```

After installing this as `lab`, ask `/graph pack:lab What is the studio of the producer of the prototype of Aura?` or `/graph pack:lab Aura > prototype > producer > studio`. Both lead to Silo. New predicates need no Python changes. Natural language uses nested `relation of` or `relation for` phrases, not unrestricted parsing. Custom graphs use normalized text identity, not automatic entity disambiguation. Use distinct labels for homonyms. `>` and initial `^` are syntax.

For books containing “Amara invented Cloud Loom. Amara founded Indigo Lab. Indigo Lab is located in Turin.”, run `/graph books Cloud Loom > inventor > ^founder > location`. This uses the existing rule-based book extractor; inspect the quotations. Session books, individual installed packs, and the typed built-in graph are separate scopes; no automatic merging of user data. The book and pack commands read at most 10,000 facts per scope and rebuild from the store each time. Books are session-specific, installed packs are not. See `test_graph99.py` for import, deletion, isolation and ambiguity tests.

## Sources and rebuild

* `companies.json`: selected fields of [datasets/s-and-p-500-companies](https://github.com/datasets/s-and-p-500-companies/tree/3193134985da92dbde3a4c4eba57359193989f5e), [Wikipedia contributors](https://en.wikipedia.org/wiki/List_of_S%26P_500_companies), [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). This adaptation is distributed under the same license. Share classes linked by CIK. Not a live market feed.
* `laureates.json`: selected factual identifiers, names, birth locations and award events from [ihuertaz/nobel](https://github.com/ihuertaz/nobel/tree/70b9d5d9eea250fc6cf2585a682ad75433c20e3a). [Travel](../v0.99-travel/README.md) supplies OurAirports. [Atlas](../v0.32/README.md) supplies mledoze/countries under ODbL 1.0. Original databases remain separate.
* Test inputs only: December 2024 S&P snapshot, OpenFlights, TidyTuesday Nobel data, [country-codes](https://github.com/datasets/country-codes) ISO currency column, GeoNames capitals from `countries.json`. Sources overlap, notably Nobel, OurAirports and company listings. Agreement is not independent proof. Inputs hash checked. `assistant.patch` restores pre-graph dispatch for the prior civic manifest in a disposable checkout (`patch -p0`).

```sh
fetch() { curl -fsSL -H 'Accept: application/vnd.github.raw+json' "https://api.github.com/repos/$1/contents/$2?ref=$3" -o "$4"; }
fetch datasets/s-and-p-500-companies data/constituents.csv 3193134985da92dbde3a4c4eba57359193989f5e /tmp/spgraph
fetch ihuertaz/nobel nobel-laureates.csv 70b9d5d9eea250fc6cf2585a682ad75433c20e3a /tmp/ihuertaz
fetch datasets/s-and-p-500-companies data/constituents.csv f455575f4e89aebf51dab5c91a470b41b68a4234 /tmp/oldsp
fetch datasets/country-codes data/country-codes.csv e7d8a8107c890ab4c308d0ee28eed5be4f5a7cc5 /tmp/codes99
fetch jpatokal/openflights data/airports.dat 2e38b7b630b1ad1341e36357ede6eb8b8247d544 /tmp/openair99
fetch rfordatascience/tidytuesday data/2019/2019-05-14/nobel_winners.csv main /tmp/nobel
export OPENBLAS_NUM_THREADS=1
python build_graph99.py /tmp
python validate_graph99.py /tmp
python -m unittest test_graph99
# Coverage check: use NQ setup in v0.99-lora and general89 in v0.89
python coverage_graph99.py /tmp
```

## Results and limitations

`final.json` compares Assistant.ask with and without graph dispatch in fresh Local tools sessions. Exact unordered sets on the first line only. 4,021 templated questions, with overlapping entities. Sector 459/503 and headquarters 446/503 on the older listing (including removed tickers). Airport → country → currency code 920/961; award → winners → modern birth countries → currency codes 535/538. Capital literal matches: airport 667/977; single-winner prizes 254/323; shared prizes 90/216. A **post-hoc** secondary scoring pass using geo32.key and mapping Washington D.C. to Washington gives 927, 316 and 212 respectively. These are scoring differences, not a model improvement. `paired.json` is the initial test, `verified.json` adds currency checks and normalization before earliest queries. Citation counts check formatting, not factual truth. Alternate reference missing or non-single-code exclusions: 23 airport and 40 prize capital cases, 39 airport and 41 prize currency cases. No dropped system errors in scored cases.

`coverage.json`: reused development prompts inspected during development, not blind. Only 3/3,608 NQ-Open and 3/1,288 trivia prompts triggered this parser. Actual chat used the graph for 3 and 1 respectively; those four normalized first-line answers were correct. Other questions were not rescored. This release does not establish an overall open-domain accuracy improvement.
