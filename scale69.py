"""Infer a base plus a scaled copy for two-quantity combined totals."""

import program10, word09


def scale(q):
    parsed = word09.parse(q)
    if not parsed or len(parsed[0]) != 2:
        return None
    nums, tokens, pos = parsed
    if not set(tokens) & {"total", "altogether", "combined", "together", "all", "sum"}:
        return None
    for i, p in enumerate(pos):
        if (
            tokens[p] in ("twice", "double", "half")
            or tokens[p + 1 : p + 3] == ["times", "as"]
            or tokens[p + 1 : p + 3] == ["%", "of"]
        ):
            j = 1 - i
            return word09.calculate(f"x{j} x{j} x{i} * +", nums)


def predict(q):
    return program10.solve(q) or scale(q) or program10.predict(q)
