import re
import word09, program10, rank69


def normalize(q):
    q = re.sub(
        r"\b(?:one |a )?(?:half|quarter)\b",
        lambda m: {"half": "0.5", "quarter": "0.25"}[m[0].split()[-1]],
        q.lower(),
    )
    return re.sub(
        r"\bone\b(?! (?:more|less|hour|day|week|month|year|minute|dollar|time))", "a", q
    )


def attempt(q):
    rows = program10.candidates(q)
    if not rows:
        return None
    z = rank69.scores(q, rows) + 0.5 * rank69.prior(rows)
    valid = [i for i, (v, code, _) in enumerate(rows) if v > 0 and v.denominator == 1]
    if valid:
        i = max(valid, key=z.__getitem__)
        return word09.calculate(rows[i][1], word09.parse(q)[0])


def retry(q, old):
    if old and old[0] > 0 and old[0].denominator == 1:
        return old
    normalized = normalize(q)
    return (attempt(normalized) if normalized != q else None) or attempt(q) or old
