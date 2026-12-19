# Explicit comparison of two selected documents

`/bridge52 Which town has a larger population? | North :: Population of 1.2 million | South :: Population of 750,000`

Select two documents via v0.50. Compare distinct extracted years (birth, death, formation), populations or species counts and show operands. Compares years only, not full dates. A number can describe another subject or reporting period. Missing, tied or unsupported comparisons use v0.51, which can guess even when the comparison is unresolved. Not a replacement for `/bridge51`.

`OPENBLAS_NUM_THREADS=1 python audit52.py /tmp/src08/hotdev /tmp/leg29` requires v0.20 reader, v0.29 WikiBio and pinned reference files (see v0.29 and v0.50). HotpotQA reused sample: 3 explicit comparisons, 1 gain, 1 loss (short title vs full name), 42/100. Biography diagnostic: seed 52 shuffle historical legislators, require distinct Wikipedia titles with birthdays and unique retrievable WikiBio summaries, take first 100 pairs of unequal years. Ask the same generated question with the two titles, give both actual summaries without structured fields, score normalized title against the older person by external reference. 65 explicit comparisons, 12→68/100. This is conditional on available documents and title identity, not a blind natural-language test. No training or default behavior change.
