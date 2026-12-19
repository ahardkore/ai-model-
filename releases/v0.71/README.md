# Experimental short arithmetic stories

`/school71 A notebook costs 5 dollars. What is the price of 7 notebooks?` tries unit matching, named comparisons, price and inventory patterns, then [v70](../v0.70/README.md). Assumes the largest quantity in a remainder problem is the initial total and matching nearby nouns denote the same items. It can misinterpret transfers, intervening events and unrelated amounts. Check the inferred calculation. No change to `/school` or `/program`.

Use v70 setup and `compare71.py` instead of `compare70.py`. ASDiv-A fold 0 was used for debugging; 111→156/195 is not blind. `python cross71.py /tmp/m67` retrains v70 separately for ASDiv-A folds 1–4 with MAWPS train fixed. Baseline always shipped v68. 444→585/829, 173 fixed and 32 lost, nominal Wilson lower bound 67.38%, below 75%. These cross-validation scores are not the performance of a single model. Folds share training stories; there may be near duplicates.

`python transfer71.py /tmp/m67 /tmp/grade67` with SVAMP.json at the same revision saved as `/tmp/m67/svamp.json`, and [GSM8K test](../v0.68/README.md) as `/tmp/grade67`. Frozen v71 before SVAMP download. On SVAMP (Patel et al.), v68→v71 206→301/1000. On GSM8K v10→v71 148→34/1319. Not a general solver. The [v72 experiment](../v0.72/README.md) is not used by the command.
