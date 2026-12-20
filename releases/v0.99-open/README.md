# Ordinary chat: scope and reproducibility

These are local data lookups and calculations, not changes to neural weights.
Run the Python scripts below from the repo root. For each family, see the sibling
`v0.99-...` folder for JSON. Local tools, fresh sessions, no answer choices;
baselines disable the relevant handler. Scores are template-specific, not pooled.
Builders check input SHA256. No network needed at runtime.

* `prizes99.py CSV` uses [ihuertaz/nobel](https://github.com/ihuertaz/nobel/blob/70b9d5d9eea250fc6cf2585a682ad75433c20e3a/nobel-laureates.csv),
  grouping factual names, dates and awards by ID. `compare_prizes99.py REF` uses the
  TidyTuesday file from ../v0.99-bio. 674→1359/1460 birth/death exact first lines;
  award year sets 819/904. Sample reused, likely shared Nobel upstream. Possible
  name aliases can conflate different people. Names for all recipients per category/year
  match exactly in 343/579 groups. `audit_prizes99.py REF CSV` resolves each returned
  name to a unique source ID and checks against reference IDs: 579/579 complete sets.
  This secondary audit tests record consistency, not independent name accuracy.
  The patch in ../v0.99-bio restores the earlier assistant for compare_bio99.py.
* `history99.py YAML` (PyYAML) uses [executive.yaml](https://github.com/unitedstates/congress-legislators/blob/869220c8d07fd1edbe61c100219e636d08aa97a8/executive.yaml).
  Consolidates continuous terms. End date exclusive for exact dates, includes both
  officeholders for transition years. Through 2025. `compare_history99.py JS` reads
  package/dist/data.js from npm us-presidents@2.0.0 as text. President ordinals
  1–46 and years 1789–2021: exact display strings 25/46 and 122/233, normalized
  first/last names with nickname mappings and Bush/Adams middle initials 45/46 and
  228/233. Reference uses George Bush without distinguishing initials. Vice presidents
  and date boundaries not covered by this benchmark.
* [Football data and license](../v0.99-football/README.md).
* `compare_calendar99.py` checks explicit Gregorian dates against SQLite, seed 990,
  200 cases each across five fixed forms including repeated years. Absolute elapsed
  days, not inclusive. ISO or named months, not numeric slash dates. 1000/1000.
* `compare_numerals99.py` requires roman==5.1 only for evaluation. Exhaustive 1–3999
  Roman conversion both directions, 150 sampled per chat format; binary/hex checks
  use Python builtins. Initial 450/600: unit converter intercepted binary → hex.
  After routing before STEM, same set 600/600.

## General questions: unresolved

`compare_open99.py GENERAL` uses compare89's pinned triviaJSON and shuffled slice
700:1288. Some prompts need missing choices. Before calculators no change (see
../v0.99-history/general.json); after calculators 0→1/588 normalized first-line
matches. The numeral question was seen during development, so this is a retest.
Substring counts include incidental matches in help text. 579 Guide responses.
Not an evaluation of generative models.

Rejected automatic extraction: to reproduce in a disposable checkout apply
`patch assistant.py < releases/v0.99-open/assistant.patch` with v0.98 indexes,
cross74 and mobile20 installed. `check_open99.py GENERAL 1000 1288` requires
relevance ≥5, reader ≥3 and same span without title at ≥8. 9 exact of 26 estimates
across 288 prompts. For the earlier experiment apply `patch open99.py < releases/v0.99-open/pilot.patch`
then run `check_open99.py GENERAL 800 1000` (19 exact of 42 estimates on 200 prompts).
Different slices, not paired. 700:800 inspected during development. No automatic
reference fallback deployed; use /sources to inspect evidence instead.
