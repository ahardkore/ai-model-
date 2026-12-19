# Two-source biography lookup

Run `python bio31.py` to download a pinned CSV and build the ignored local people31.db. For both sources, also follow v0.29–30 setup. Try `/bio When was Barack Obama born?` or `/bio When was Q2908 born?`. `/bio30` retains the prior reader. Only `/bio` checks the additional index; `/biosearch` searches WikiBio. No model training or general `/fact` changes.

Wikidata contributors (CC0), [archived birth data via 01fade](https://github.com/01fade/birthday-buddies/blob/ed580369dbf4a8248e4a6d97299fde2bf5815fff/wikidata/archive/births_20_1900-2021.csv). 42,428 rows, 41,874 distinct IDs. Historical snapshot, not current facts. A unique name in the archive does not guarantee identity. Multiple distinct results are skipped. Year mismatches and different recognized full dates show both sources rather than a single prediction. Agreement may reflect shared underlying sources.

`python compare31.py /tmp/leg29` uses the same reference file and selection as v0.29. Exact year agreement, not person identification or full-date verification. Reused development evidence. 56 fixes, 1 loss due to conflict, 38 disagreements, 6531 unanswered. See years.json. No independent acceptance claim.
