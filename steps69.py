"""Alternative calculation review: preserve the current prediction first."""

import re
import word09, program10, rank69, retry69


def extra(q):
    text = retry69.normalize(q)
    parsed = word09.parse(text)
    if not parsed:
        return
    nums, tokens, positions = parsed
    if len(nums) > 5:
        return
    cues = set(tokens)
    total = bool(cues & {"altogether", "combined", "total", "together", "sum", "all"})
    if text != q.lower():
        for value, code, _ in program10.candidates(text):
            yield 0.1, word09.calculate(code, nums)
    for i, n in enumerate(nums):
        if n <= 0:
            continue
        scale = (
            n < 1
            or tokens[positions[i]] in ("twice", "double")
            or "times" in tokens[positions[i] + 1 : positions[i] + 3]
        )
        if not scale:
            continue
        for j in range(len(nums)):
            if i == j:
                continue
            remainder = [k for k in range(len(nums)) if k not in (i, j)]
            for op in ("+", "-"):
                code = f"x{j} x{j} x{i} * {op}"
                for k in remainder:
                    code += f" x{k} +"
                yield (3 if total == (op == "+") else 1) / (
                    1 + len(remainder)
                ), word09.calculate(code, nums)
    if len(nums) >= 3:
        for i in range(1, len(nums)):
            head = "x0" + "".join(f" x{j} *" for j in range(1, i))
            tail = f"x{i}" + "".join(f" x{j} *" for j in range(i + 1, len(nums)))
            for op in ("+", "-", "/"):
                yield 0.4, word09.calculate(head + " " + tail + " " + op, nums)


def choices(q):
    exact = program10.solve(q)
    if exact:
        return [exact]
    rows = program10.candidates(q)
    result = []
    seen = set()

    def add(pair):
        if pair and pair[0] not in seen:
            result.append(pair)
            seen.add(pair[0])

    if rows:
        nums = word09.parse(q)[0]
        a = rank69.prior(rows)
        b = rank69.scores(q, rows)
        add(word09.calculate(rows[a.argmax()][1], nums))
        for i in (-(b + 0.5 * a)).argsort():
            if rows[i][0] > 0 and rows[i][0].denominator == 1:
                add(word09.calculate(rows[i][1], nums))
            if len(result) >= 2:
                break
    for _, pair in sorted(extra(q), key=lambda p: -p[0]):
        if pair and pair[0] > 0 and pair[0].denominator == 1:
            add(pair)
    if rows:
        for i in (-a).argsort():
            add(word09.calculate(rows[i][1], nums))
    return result
