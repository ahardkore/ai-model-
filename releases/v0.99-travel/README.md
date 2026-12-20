# Offline travel facts

Available in ordinary chat, including Local tools → Default. Examples:

- `What is the nearest airport to Mills, Wyoming?`
- `What city does CPR serve?` · `ICAO for LHR` · `What's the airport code for KJFK?`
- `How many miles from JFK to LAX?` · `Distance between London, UK and Paris, France`
- `What time zone is Osaka, Japan in?` · `Coordinates of Casper, WY`
- `Convert 2026-07-01 14:00 from Mills, WY to London, UK`

Use uppercase three-letter IATA codes for distance queries. Specify a country or US state after a comma for ambiguous places. Distances use a sphere of radius 6,371.0088 km, not roads or flown paths. Nearest means nearest listed airport with scheduled service and an IATA code, including across borders. Snapshots do not provide live flights. Location coordinates are representative points, not boundaries. The local time converter requires an IANA time-zone database (system or tzdata), reports both instants in repeated hours and identifies clock gaps. It uses only resolved cities, not estimated zones.

## Data and rebuild

- [GeoNames](https://www.geonames.org/) via geonamescache 3.0.0, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). `cities.zip` (223,424 populated-place records from the 500 tier, not a complete gazetteer) keeps names, country, admin code, position, zone and ID in 128 compressed shards. `states.json.gz` contains US state names. `zones.json.gz` maps 7,395 airport codes to nearby zones and GeoNames IDs. Derived tables distributed under CC BY 4.0. City lookups cache eight shards. Country resolution reuses the separate [v0.32 atlas](../v0.32/README.md).
- [OurAirports](https://ourairports.com/data/) public domain snapshot, David Megginson and contributors. `airports.json.gz`: 9,052 entries with three-letter codes not marked closed, across 239 country/territory codes. Includes heliports and seaplane bases. Some ICAO fields are absent. No assumption that historical codes remain current.
- Evaluation only: [OpenFlights](https://openflights.org/data.php) airports.dat (ODbL, includes OurAirports records; not independent), [nycflights13](https://nycflights13.tidyverse.org/) flights.rda (2013 US Bureau of Transportation Statistics). No test rows bundled.

Rebuild only: Python 3.11, geonamescache 3.0.0, numpy 1.26.4, scikit-learn 1.6.1. Validation also uses pyreadr 0.5.9, pandas 2.3.3. Inputs hash checked. From repository root:

```sh
fetch() { curl -fsSL -H 'Accept: application/vnd.github.raw+json' "https://api.github.com/repos/$1/contents/$2?ref=$3" -o "$4"; }
fetch davidmegginson/ourairports-data airports.csv d1f7235c9ac8b4356cc8626fd2d70604a241a25a /tmp/air99
fetch jpatokal/openflights data/airports.dat 2e38b7b630b1ad1341e36357ede6eb8b8247d544 /tmp/openair99
fetch tidyverse/nycflights13 data/flights.rda df98ef215aa8216fe0838a0b8ac5bada646d814c /tmp/flights99
export OPENBLAS_NUM_THREADS=1
python build_travel99.py /tmp/air99
python build_zones99.py
python validate_travel99.py /tmp/openair99 /tmp/flights99 1000
python validate_travel99.py /tmp/openair99 /tmp/flights99 1000 replicate
python validate_zones99.py /tmp/openair99 /tmp/flights99
```

## Evaluation protocol

Assistant.ask, Local tools, Default, fresh sessions, travel route disabled vs enabled. First line only. Templates, not unconstrained conversation. OpenFlights airport rows with both codes shuffled with seed 2999. First 1,000 and next 1,000 use different wording; each airport supplies three correlated questions. Zone samples separately require municipality and a slash in the zone; municipalities may repeat. Country aliases resolved through geo32. All misses count, including clarifications. Flight distances use all 224 unique NYC airport–destination pairs, median reported distance per pair and 1% relative tolerance. Early smoke checks included these routes. Three routes used a historical airport code not in the snapshot. No historical overrides.

`paired.json` predates zone fallback and paraphrases (apply `first.patch` with patch -p0 in a disposable copy). `final.json` and `confirm.json` test the current implementation. `zones.json` also checks UTC offsets at midnight UTC on the 15th of each month in 2026, not every instant. If a city is absent, an explicit country and matching airport municipality can provide an estimate: nearest same-country place within 50 km, up to three nearest places agreeing, matching airport proxies agreeing. Estimates are labeled. This may be wrong near borders. The reported clock-offset check includes direct and proxy answers. `assistant.patch` restores pre-travel dispatch for historical manifests including v0.99-lora and v0.99-blend.

## Results

- 220/224 within 1% of recorded distances; 221 returned, median relative error 0.206% among returned estimates.
- ICAO 934+911, IATA 933+910, country 953+945 with aliases (935+927 literal). Combined 5,586/6,000 normalized, 5,550 literal. OpenFlights shares sources with the deployed data.
- Time zone ID 510 → 620 on the first thousand, 585 on the second. Across both, 1,393 zone answers, 1,205 exact IDs and 1,368 matching sampled offsets out of 2,000 requests. The missing 607 count as misses. No claim about general QA.
