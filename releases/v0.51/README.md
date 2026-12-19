# Directed two-document reading

`/bridge51 Where was the author of Riverbird born? | Riverbird :: Riverbird was written by Clara Stone. | Clara Stone :: Clara Stone was born in Bristol.`

Requires the v0.20 reader. Same pair selection as v0.50. When one body contains the other title after content-token normalization and the question does not already name that title, read only the destination body with the inferred name appended to the question. Otherwise read both. A title match can be coincidental. `/bridge` retains its original behavior.

`python compare51.py /tmp/src08/hotdev` tests title prefixes with and without explicit entity hints. Both lost accuracy. `python focus51.py /tmp/src08/hotdev` tests the subsequent focused variant: 37 links, 39→42 correct overall (6 fixed, 3 lost). Reused HotpotQA development sample with distractors, not independent; see v0.50 for licensing, setup and scoring. No weights changed.
