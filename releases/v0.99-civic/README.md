# Historical US congressional records

Use Local tools and Default chat. No model downloads required. Examples:

- Who were Wyoming’s US senators in 2007?
- Who represented Wyoming in the Senate on January 15, 2007?
- Who represented California's 12th congressional district in the House in 2015?
- What state did Barack Obama represent in the Senate during the 110th Congress?
- When was Senator Barack Obama born?
- How old was Joe Biden when he first entered the Senate?
- What state did the vice president in 2023 previously represent in the Senate?
- What was the party breakdown of the House and Senate on July 1, 2012?

The compiled archive has 12,785 distinct Bioguide IDs, including 12,771 congressional records. Terms are split at party changes when recorded. Names, aliases, dates, chambers, districts, states and parties only; no contact files. IDs link to https://bioguide.congress.gov/search/bio/ followed by the ID. Dates from 1789–2025 or the 1st–118th Congress are supported. Terms are treated as start-inclusive, end-exclusive; transitions and early dates may be imprecise. A period returns anyone serving during it, not a simultaneous roster. Summary endpoints do not imply continuous service; last listed ends may be scheduled. Party breakdown counts distinct people in state delegations by first affiliation in the interval, excluding territories/DC. This is not control, caucusing, an election result, or a vacancy count. No assumption about executive holders without a shared ID. Ambiguous aliases can remain unresolved. Dates and party labels reflect the source snapshot, not live data.

## Sources and rebuild

[United States project](https://github.com/unitedstates/congress-legislators/tree/869220c8d07fd1edbe61c100219e636d08aa97a8), public domain. State spelling from the separate [GeoNames state table](../v0.99-travel/README.md). [FiveThirtyEight, Congress Age](https://github.com/fivethirtyeight/data/tree/4c1ff5e3aef1816ae04af63218015066e186c147/congress-age) for evaluation only. House data comes from the same project; Senate data mostly comes from the New York Times Congress API, with shared birthday sources. Not an independent test of the underlying archive. No evaluation CSV shipped.

Run from the repository root with Python 3.11, PyYAML with LibYAML for rebuilding, and the normal Grove dependencies. Files are SHA-256 checked. `assistant.patch` applied with `patch -p0` in a disposable copy restores pre-civic dispatch for the travel manifest.

```sh
fetch() { curl -fsSL -H 'Accept: application/vnd.github.raw+json' "https://api.github.com/repos/$1/contents/$2?ref=$3" -o "$4"; }
rev=869220c8d07fd1edbe61c100219e636d08aa97a8
for kind in historical current; do fetch unitedstates/congress-legislators legislators-$kind.yaml $rev /tmp/leg$kind; done
fetch unitedstates/congress-legislators executive.yaml $rev /tmp/exec
fetch fivethirtyeight/data congress-age/congress-terms.csv 4c1ff5e3aef1816ae04af63218015066e186c147 /tmp/terms99
export OPENBLAS_NUM_THREADS=1
python build_civic99.py /tmp
python validate_civic99.py /tmp/terms99
python validate_composition99.py /tmp/terms99
```

## Evaluation

`paired.json`: fresh Local tools sessions, Assistant.ask, new route off vs on. Templated questions from all observed state/chamber/Congress groups in the 80th–113th Congress data. For each delegation the entire returned Bioguide ID set must match, not a name substring. House 1,684/1,700, Senate 1,650/1,688. A separate query uses each distinct ID's first CSV record, asking by name, chamber and Congress without providing its ID. Exact first-line state 3,169/3,192; this is not ID accuracy. Baseline zero on those strict criteria. The 113th reference stops in February 2014, before the term ended. Other disagreements include conflicting identifiers, special elections and changes in spelling. The questions are correlated, not a general QA score.

`composition.json`: 34 additional two-chamber queries. Compared distinct people per party against first CSV affiliations. The Democrat vs Republican ordering or tie matched in 68/68 chamber comparisons. Both counts exact in only 18/68, within two each in 62/68. Do not use the ordering score as evidence of exact count accuracy. Other parties, dates and biographical calculations are not covered by this benchmark.
