# Comparing facts in ordinary chat

Examples: `Which planet is hotter, Mercury or Venus?`, `Is Japan larger than Italy?`, `What is the second highest mountain in the world?`, `What is the capital of the largest country in South America?`. No downloads needed for chat. Deterministic parsing resolves two entities or a ranked collection, compares one numeric field, and can join a selected country back to its capital or currency. Ranks first through tenth, within the available set. Existing `/sources` is still passage search, not this comparator.

* Eight planets: [NASA fact sheet snapshot via devstronomy](https://github.com/devstronomy/nasa-data-scraper/tree/d66b886c6f3715b0474651fed850e9da2c38fe5c). Selected fields, not current orbital positions. Size means equatorial diameter, temperature means mean temperature, Sun distance uses the table's nominal distance. No dwarf planets.
* 109 ranked peaks: [HighestMountains](https://github.com/BoksicIva/HighestMountains/tree/18bf58ebe627f8e9a4ab68258b69030b7820d234). Historical rounded summit elevations above sea level, not base-to-peak heights or current survey precision. For example the snapshot lists Everest at 8,848 m.
* Area and population: [v85 sources](../v0.85/README.md). Global/regional rankings use the 194 entries marked independent by [mledoze](https://github.com/mledoze/countries/tree/6c664e0cd98199a5b5073f3349a3e44bf5279fac); `countries.json` and the country mapping in `un.json` use the [ODbL atlas](../v0.32/LICENSE-countries.md). A region uses the atlas assignment and **whole** country area, not the portion in a continent. Population rankings cover 193 with World Bank 2025 values, excluding Vatican City. Pairwise questions can include territories. If either World Bank observation is missing, use [UN DESA Population Division, World Population Prospects 2024, medium projection](https://github.com/PPgp/wpp2024/tree/2da7768ae64fc74105d3f9e98f9a74d37b62f99a) for **both** countries when available. `un.json` converts the 2025 column from thousands to people. See [UN data](https://population.un.org/wpp/), [CC BY 3.0 IGO](https://creativecommons.org/licenses/by/3.0/igo/). No live updates.

## Paired evaluation

[Country-json](https://github.com/samayo/country-json/tree/eeb9241cc9854cb1195d43d2af7e62412f1a69fd) supplies external names and targets. Fixed English yes/no templates, random direction, independent chat sessions. Exclude missing/zero values and equal pairs; compare adjacent values in the external ordering separately from a seed-99 sample of nonadjacent pairs. Repeated countries, differing observation dates, boundaries and name conventions prevent general accuracy claims. A response without a leading yes/no counts as a miss; earlier Local tools got zero with this format. The retest adds aliases and UN fallback after examining missing entities, not a blind score. No evidence that gains transfer to unrelated trivia.

| Reference agreement | Initial | Retest |
|---|---:|---:|
| Area, random | 292/300 | 298/300 |
| Area, adjacent | 206/238 | 212/238 |
| Population, random | 211/300 | 259/300 |
| Population, adjacent | 114/239 | 127/239 |

From the root:

```sh
d=$(mktemp -d)
get() { curl -fsSL -H 'Accept: application/vnd.github.raw+json' "https://api.github.com/repos/$1/contents/$2?ref=$3" -o "$d/$4"; }
get samayo/country-json src/country-by-surface-area.json eeb9241cc9854cb1195d43d2af7e62412f1a69fd surface-area-99
get samayo/country-json src/country-by-population.json eeb9241cc9854cb1195d43d2af7e62412f1a69fd population-99
OPENBLAS_NUM_THREADS=1 python compare99.py "$d"
patch -s -o "$d/initial.py" compare_facts99.py < releases/v0.99/initial.patch
sed "s@  compare_facts99.py@  $d/initial.py@" releases/v0.99/frozen.sha256 | sha256sum -c -
# Optional data rebuild
get devstronomy/nasa-data-scraper data/csv/planets.csv d66b886c6f3715b0474651fed850e9da2c38fe5c planets99
get BoksicIva/HighestMountains HighestMountains.csv 18bf58ebe627f8e9a4ab68258b69030b7820d234 peaks99
get mledoze/countries countries.json 6c664e0cd98199a5b5073f3349a3e44bf5279fac countries.json
get PPgp/wpp2024 data-raw/popprojMed.txt 2da7768ae64fc74105d3f9e98f9a74d37b62f99a un99
python build99.py "$d"
```
