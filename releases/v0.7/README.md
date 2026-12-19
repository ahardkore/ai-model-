# Grove v0.7 · local mathematics and science tools

This release adds deterministic calculators and a small learned arithmetic program selector. It does not replace or fine-tune the chat model. The dashboard, CLI assistant and voice service share the same text router. No internet service is required for calculation. Run `sh install.sh` after upgrading. Math uses [SymPy](https://github.com/sympy/sympy), unit conversion uses [Pint](https://github.com/hgrecco/pint), and atomic data uses [periodictable](https://github.com/pkienzle/periodictable). The symbolic worker runs in a separate process with an eight-second timeout; cold imports can be significant on a Pi.

## Evaluation

* `formulae.json`: 79/79 curated developer regression checks, **not** an independent accuracy estimate. Math compares reference strings. Formula and conversion checks compare the expected unit and numeric value at 1e-4 relative tolerance and 1e-14 absolute tolerance. These checks bypass language interpretation. Unit tests additionally cover chemistry, explicit commands, mismatched units and selected English requests.
* `word_problems.json`: the new narrow English command translator matched 0/1,000 external questions. This measures only this translator, not a chat model.
* `programs.json`: the separate `/word` experimental program ranker attempted 357/1,000 and got 36 correct (3.6% overall; 10.1% of attempts). Exact rational comparison to the final reference number, no credit for unsupported prompts. Zero exact training question overlaps. These are the first 1,000 [GSM8K](https://github.com/openai/grade-school-math) test questions in source order; the same set has been used in prior development. Not a blind competition score. No external dataset files are bundled.

`Grove-Word-v0.7.npz` contains two float16 linear classifiers using hashed words, local quantity context and numeric relationships. Of 7,473 training rows, 1,245 admitted a candidate expression matching the final reference. Training distributes probability over matching expressions (some are coincidental). At inference the model ranks 6 or 108 ordered expressions over two or three numbers and sums votes for equivalent answers. It does not understand units, intermediate facts or arbitrary narratives. Quantities such as implicit constants, signs, fractions and compound number words may be misread. Inspect the expression; prefer explicit tools when you know the formula.

## Reproduce

With the training and test JSONL files from `grade_school_math/data` in the linked repository, use the environment from the installer and run at the repository root. `word07.py` overwrites the program weights and program report. The fixture lab only needs the test file for the optional coverage check.

```sh
.venv/bin/python stem_lab.py /path/to/test.jsonl
.venv/bin/python word07.py /path/to/train.jsonl /path/to/test.jsonl
.venv/bin/python -m unittest test_stem07
```

Science uses idealized scalar textbook models: constant speed, parallel work, near-Earth potential, DC power, ideal resistors, steady conduction, ideal gas, point masses and circular orbits. No uncertainty propagation or general physical feasibility checks. Chemistry supports neutral formulae and unique positive balances up to scale; atom counts do not establish reaction feasibility. Biology is a small reference, not a trained expert. No physical Raspberry Pi measurements were taken for this release.
