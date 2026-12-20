# AIMA Zebra constraint solver

An offline standard-library CSP solver for the classic five-house Zebra puzzle, exposed only for `/zebra` and the two exact supported questions `Who owns the zebra?` and `Who drinks water?`. It checks consistency and uniqueness before answering. Unknown question forms return no match; contradictory clue sets have no solution.

The clue set is adapted from [`aimacode/aima-data/zebra.cnf`](https://github.com/aimacode/aima-data/blob/master/zebra.cnf). The repository's [`LICENSE.md`](https://github.com/aimacode/aima-data/blob/master/LICENSE.md) identifies CC BY 4.0. This implementation transcribes the 15 classic clues, not the CNF file itself. Attribution: aimacode contributors, *aima-data*, Zebra problem encoding by Jon Freeman (1994), CC BY 4.0. No puzzle dataset or external package is bundled.

```text
/zebra
Who owns the zebra? → Japanese
Who drinks water? → Norwegian
```

The solver models five categories as permutations of five house positions, applies unary and binary constraints with arc consistency, then backtracks to check for a unique assignment. Regression tests verify the answer, all five house assignments, unsupported-question abstention and a contradictory clue.

This is a narrow classical-constraint-solving feature—not general reasoning or open-domain knowledge. It demonstrates a tractable use of AIMA material without importing large data or dependencies.
