"""Generate and rank auditable plans for a single rectangular CSV table."""

import csv, io, re, unicodedata
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple
import numpy as np
import select65

MODEL = Path(__file__).parent / "models/Grove-Tables-v0.99.npz"


class Plan(NamedTuple):
    values: tuple
    operation: str
    column: str
    rows: tuple


def parse(text):
    rows = [
        tuple(v.strip() for v in line)
        for line in csv.reader(io.StringIO(text.lstrip("\ufeff")), strict=True)
        if any(s.strip() for s in line)
    ]
    if len(rows) < 2 or not all(len(r) == len(rows[0]) for r in rows):
        raise ValueError("Expected one header row and rectangular CSV data.")
    return rows[0], rows[1:]


def key(s):
    return " ".join(
        re.findall(
            r"\w+",
            unicodedata.normalize("NFKD", s.casefold())
            .encode("ascii", "ignore")
            .decode(),
        )
    )


def numeric(s):
    m = re.fullmatch(
        r"([$€£]?)([+−-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*([a-zA-Z%²³]*)", s
    )
    if m and len(m[2]) <= 20:
        return Decimal(m[2].replace(",", "").replace("−", "-")), m[1] + m[3]


def norm(s):
    n = numeric(s.strip())
    return str(n[0].normalize()) if n and not n[1] else " ".join(s.casefold().split())


STOP = set(
    "is of in was on by the for are that this it a an and which what who how many did were at to from or with".split()
)


def tokens(s):
    return {
        w.removesuffix("s") if len(w) > 3 else w
        for w in key(s).split()
        if w not in STOP
    }


def plans(table, question):
    headers, rows = table
    n = len(rows)
    q = " " + key(question) + " "
    words = tokens(q)
    h = [tokens(s) for s in headers]
    cues = [
        bool(re.search(r"\b(?:" + pattern + r")\b", q))
        for pattern in [
            "how many|number of|count",
            "total|sum|combined",
            "average|mean",
            "difference|more .* than|fewer .* than",
            "most|highest|largest|greatest|longest|maximum|biggest|top",
            "least|lowest|smallest|shortest|minimum|fewest",
            "first|earliest|oldest",
            "last|latest|recent|newest",
            "after|next|following",
            "before|previous|prior",
            "different|distinct|unique",
            "who|whose",
            "when|year",
            "where|city|country",
            "which",
            "how much",
            "or",
            "all|list|names",
        ]
    ]
    cols = list(zip(*rows, strict=False))
    numbers = [[numeric(s) for s in col] for col in cols]
    matches = {}
    features = []
    out = []
    for j, col in enumerate(cols):
        for i, s in enumerate(col):
            k = key(s)
            if k and " " + k + " " in q and k not in STOP:
                matches.setdefault((j, k), []).append(i)
    matches = sorted(matches.items(), key=lambda item: -len(item[0][1]))[:5]

    def cf(j):
        if j < 0:
            return [0] * 7
        return [
            j,
            len(h[j] & words),
            len(h[j] & words) / max(1, len(h[j])),
            bool(h[j] & {"name", "player", "team", "country", "city", "year", "date"}),
            bool(h[j] & {"year", "date", "season"}),
            bool(h[j] & {"rank", "position", "place", "no"}),
            bool(h[j] & tokens(q[:24])),
        ]

    colfeatures = [cf(j) for j in range(len(headers))] + [cf(-1)]
    groups = [(list(range(n)), -1, "")] + [(ids, j, k) for (j, k), ids in matches]
    if len(matches) >= 2:
        a, b = matches[:2]
        both = set(a[1]) & set(b[1])
        union = set(a[1]) | set(b[1])
        groups.append((sorted(both or union), a[0][0], a[0][1] + " " + b[0][1]))
    for ids, filtercol, token in groups:
        base = (
            cues
            + [
                n,
                len(headers),
                len(matches),
                len(ids),
                len(ids) / n,
                len(token),
                filtercol >= 0,
            ]
            + colfeatures[filtercol]
        )

        def add(op, j, selected, values, sort=-1, token=token, base=base, filtercol=filtercol):
            values = tuple(dict.fromkeys(v for v in values if v))
            if not values:
                return
            label = (
                op
                + (" " + headers[sort] if sort >= 0 else "")
                + (" matching " + token if token else "")
            )
            out.append(
                Plan(
                    values,
                    label,
                    headers[j] if j >= 0 else "",
                    tuple(i + 1 for i in selected),
                )
            )
            v = values[0]
            features.append(
                base
                + [
                    op == s
                    for s in (
                        "count",
                        "distinct",
                        "pick",
                        "first",
                        "last",
                        "next",
                        "previous",
                        "min",
                        "max",
                        "sum",
                        "mean",
                        "difference",
                    )
                ]
                + colfeatures[j]
                + colfeatures[sort]
                + [
                    j == sort,
                    j == filtercol,
                    sort == filtercol,
                    len(values),
                    len(v),
                    numeric(v) != None,
                    " " + key(v) + " " in q,
                    selected[0] == 0,
                    selected[0] == n - 1,
                ]
            )

        add("count", -1, ids, [str(len(ids))])
        for j, col in enumerate(cols):
            if cues[10]:
                add("distinct", j, ids, [str(len(set(col[i] for i in ids) - {""}))])
            if filtercol >= 0 or cues[17]:
                add("pick", j, ids, [col[i] for i in ids])
            if len(ids) > 1:
                for op, i in [("first", ids[0]), ("last", ids[-1])]:
                    add(op, j, [i], [col[i]])
            if filtercol >= 0 and len(ids) == 1:
                for op, i in [("previous", ids[0] - 1), ("next", ids[0] + 1)]:
                    if 0 <= i < n:
                        add(op, j, [i], [col[i]])
            if len(ids) < 2:
                continue
            nums = [(numbers[j][i], i) for i in ids if numbers[j][i] is not None]
            if len(nums) < 2 or len({v[1] for v, i in nums}) != 1:
                continue
            vals = [v[0] for v, i in nums]
            if len(nums) == len(ids):
                for op, num in [
                    ("sum", sum(vals)),
                    ("mean", sum(vals) / len(vals)),
                    ("difference", max(vals) - min(vals)),
                ]:
                    add(op, j, ids, [format(num, "f")])
            for op, target in [("min", min(vals)), ("max", max(vals))]:
                selected = [i for v, i in nums if v[0] == target]
                for dest, c in enumerate(cols):
                    add(op, dest, selected, [c[i] for i in selected], j)
    return out, np.asarray(features, dtype="f")


@lru_cache(1)
def load():
    with np.load(MODEL, allow_pickle=False) as z:
        return dict(z)


def solve(table, q):
    candidates, x = plans(table, q)
    return candidates[int(select65.predict(x, load()).argmax())]
