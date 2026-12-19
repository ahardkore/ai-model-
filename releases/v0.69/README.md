# Experimental multi-step ranking

`/steps69 Mia buys 3 books for $5 each and 2 pens for $4 each. How much did she pay in total?` uses the same candidate programs and explicit arithmetic as `/program`, with a new tree ensemble plus 0.5 times the existing neural score. The calculation is an estimate, not proof of correct interpretation. Neither `/program` nor `/school` changed.

[OpenAI GSM8K](https://github.com/openai/grade-school-math/tree/master/grade_school_math/data), [MIT](../v0.9/GSM8K-LICENSE.txt). Set `OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1`. `python train69.py /tmp/train69` takes train.jsonl and requires scikit-learn 1.6.1; inference uses NumPy. Exclude each question's hash fold from its program bank; train on 2,535 groups containing a numerically correct candidate. 120 trees, 141 features, including paired quantity units and rate cues. Numerical agreement can be coincidental. Check exported scores against sklearn on 512 samples.

`python compare69.py /tmp/grade67` takes test.jsonl. Reused development set, not independent validation. Tree alone 147, neural 148, best observed blend 156/1319 (40 fixed, 32 lost); top-five diagnostics exclude explicit solves and count programs not unique values. This is far below 75%. No default switch.

Rejected diagnostics on the same file: audit69.py retries nonpositive or noninteger outputs (no gains); review69.py adds alternate quantity parses, repeated variables and grouped products, measuring unique results including explicit solves (pool coverage 434→482 but top three tied; not deployed); checkscale69.py tests a two-quantity scaled-total heuristic (one regression). Reports in this folder. Candidate pool coverage is not answer accuracy.
