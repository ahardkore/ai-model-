import json, sys, re
from collections import Counter
from fractions import Fraction
from pathlib import Path
from benchmark09 import tally
import arithmetic12, arithmetic37, calculation23


def evaluate(rows):
    scores = Counter()
    seen = set()
    for expr, y in rows:
        if (expr, y) in seen:
            continue
        seen.add((expr, y))
        hits = []
        for solver in (arithmetic12, arithmetic37):
            try:
                hits.append(solver.calculate("answer = " + expr) == y)
            except (SyntaxError, ArithmeticError, ValueError, RecursionError):
                hits.append(False)
        tally(scores, *hits)
    return scores


def steps(path):
    for line in path.read_text().splitlines():
        for expr, y in re.findall(
            r"<<([^=<>]+)=([^<>]+)>>", json.loads(line)["answer"]
        ):
            yield expr, Fraction(y)


if __name__ == "__main__":
    excluded = Counter()
    cases = (
        (q, y)
        for prefix in ("", "dd", "dq")
        for _, q, y in calculation23.external(Path(sys.argv[1]), excluded, prefix)
    )
    print(
        json.dumps(
            dict(
                decimal=evaluate(cases),
                excluded=excluded,
                steps=evaluate(steps(Path(sys.argv[2]))),
            ),
            indent=2,
        )
    )
