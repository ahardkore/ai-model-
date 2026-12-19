# Short arithmetic stories

`/school Anna needs 60 beads for a necklace. She already has 14. How many more beads does she need?`

The optional NumPy solver reuses program10's explicit cases, then uses kernel ridge regression on word and masked structure n-grams to select prefix equations. It binds numbers in order and evaluates using fractions. Favors nonnegative integer answers, including reversing simple subtraction and some division results. May ignore important quantities. Not appropriate for signed changes, general ratios or long problems. `/program` unchanged.

Source and license: [v67](../v0.67/README.md). Set `OPENBLAS_NUM_THREADS=1`. Install SciPy for training only. `python train68.py /tmp/m67/train.csv` builds shipped fold-0 model. `python compare68.py /tmp/m67` reproduces development pilot. `python cross68.py /tmp/m67` downloads folds 1–4 from the pinned mirror and retrains separately in temporary storage. Frozen hashes recorded before retrieving those folds. Training folds overlap; these are cross-validation results, not four independent tests of shipped weights. Replace placeholders with numbers, exclude parsed duplicates with identical quantities in training or earlier in that fold's dev set. Exact Fraction equality, missing answers counted wrong. Similar templates and different quantities can cross splits.

Pilot 61→239/312. Four remaining folds 261→1006/1295, 779 fixed, 34 lost. Nominal Wilson 95% lower bound 75.34%, ignoring correlations. No general acceptance: `python transfer68.py /tmp/grade67` on [OpenAI GSM8K test.jsonl](https://github.com/openai/grade-school-math/tree/master/grade_school_math/data) with shipped weights regressed 148→28/1319. See [MIT notice](../v0.9/GSM8K-LICENSE.txt). No teacher involved.
