"""Explicit field calculations, with separate learned interpretation for free text."""

import csv, sqlite3, re
from contextlib import closing
from decimal import localcontext
import tables99 as t

HELP = "Use /table BOOK_NUMBER question, e.g. /table 1 sum Profit where Region = West"
OPS = {
    "total": "sum",
    "sum": "sum",
    "average": "mean",
    "mean": "mean",
    "maximum": "max",
    "highest": "max",
    "max": "max",
    "minimum": "min",
    "lowest": "min",
    "min": "min",
    "count": "count",
}


def fold(text):
    return " ".join(text.casefold().split())


def direct(table, q):
    headers, rows = table
    fields = [fold(x) for x in headers]
    text = fold(q).rstrip("?")
    # Named projections: choose the return column independently of the sort field.
    match = re.fullmatch(
        r"(?:which|what) (.+?) (?:has|had|with) (?:the )?(highest|lowest|maximum|minimum|largest|smallest) (.+)",
        text,
    )
    if match and match[1] in fields and match[3] in fields:
        op = "max" if match[2] in ("highest", "largest", "maximum") else "min"
        selected = direct(table, op + " " + match[3])
        dest = fields.index(match[1])
        values = tuple(dict.fromkeys(rows[i - 1][dest] for i in selected.rows))
        if not all(values):
            raise ValueError("Missing value in " + headers[dest] + ".")
        return t.Plan(values, op + " " + selected.column, headers[dest], selected.rows)
    lookup = re.fullmatch(r"(?:what (?:was|is) (?:the )?)?(.+?) (?:for|in) (.+)", text)
    if lookup and lookup[1] in fields:
        j = fields.index(lookup[1])
        ids = [
            i
            for i, row in enumerate(rows)
            if any(k != j and fold(v) == lookup[2] for k, v in enumerate(row))
        ]
        if not ids:
            raise ValueError("No matching rows.")
        return t.Plan(
            tuple(dict.fromkeys(rows[i][j] or "(empty)" for i in ids)),
            "lookup " + lookup[2],
            headers[j],
            tuple(i + 1 for i in ids),
        )
    expr = re.sub(
        r"^(?:(?:what is|what was|calculate|find|give me) )?(?:the )?", "", text
    )
    m = re.fullmatch(r"(" + "|".join(OPS) + r") (?:of )?(.+)", expr)
    if not m:
        return
    op = OPS[m[1]]
    tail = m[2]
    name, sep, condition = tail.partition(" where ")
    if not sep and name not in fields:
        for field in sorted(fields, key=len, reverse=True):
            if name.startswith(field + " in "):
                name, condition = field, name[len(field) + 4 :]
                break
    if name not in fields and not (op == "count" and name == "rows"):
        if sep or text.startswith(tuple(key + " " for key in OPS)):
            raise ValueError("Unknown column. Available: " + ", ".join(headers))
        return
    ids = list(range(len(rows)))
    if sep:
        col, eq, value = condition.partition("=")
        col = col.strip()
        value = value.strip()
        if not eq or col not in fields:
            raise ValueError("Use where COLUMN = VALUE.")
        k = fields.index(col)
        ids = [i for i in ids if fold(rows[i][k]) == value]
    elif condition:
        if condition.startswith("the ") and not any(
            fold(v) == condition for r in rows for v in r
        ):
            condition = condition[4:]
        cols = {j for r in rows for j, v in enumerate(r) if fold(v) == condition}
        if len(cols) != 1:
            raise ValueError("Specify the filter as where COLUMN = VALUE.")
        k = cols.pop()
        ids = [i for i in ids if fold(rows[i][k]) == condition]
    label = "rows" if name == "rows" and op == "count" else headers[fields.index(name)]
    if op == "count":
        if name != "rows":
            ids = [i for i in ids if rows[i][fields.index(name)]]
        result = str(len(ids))
    else:
        if not ids:
            raise ValueError("No matching rows.")
        j = fields.index(name)
        numbers = [t.numeric(rows[i][j]) for i in ids]
        if not all(numbers) or len({u for _, u in numbers}) != 1:
            raise ValueError(
                "Expected numeric cells with consistent units in " + label + "."
            )
        values = [v for v, _ in numbers]
        unit = numbers[0][1]
        with localcontext() as ctx:
            ctx.prec = 50
            result = (
                sum(values)
                if op == "sum"
                else (
                    sum(values) / len(values)
                    if op == "mean"
                    else max(values) if op == "max" else min(values)
                )
            )
            if op in ("min", "max"):
                ids = [i for i, v in zip(ids, values, strict=False) if v == result]
            result = format(result.normalize(), "f")
        if unit:
            result += " " + unit
    return t.Plan((result,), op, label, tuple(i + 1 for i in ids))


def respond(path, session, arg):
    num, _, q = arg.strip().partition(" ")
    if not re.fullmatch("[0-9]{1,18}", num) or not q.strip():
        return HELP
    with closing(sqlite3.connect(path)) as db:
        if not db.execute("select 1 from sqlite_master where name='books'").fetchone():
            return "Import a CSV file first."
        row = db.execute(
            "select name,chars from books where id=? and session=?", (int(num), session)
        ).fetchone()
        if not row or not row[0].lower().endswith(".csv"):
            return "No CSV with this number in this session."
        if row[1] > 2000000:
            return "Use a CSV with at most 2 million characters."
        body = "".join(
            r[0]
            for r in db.execute(
                "select body from book_text where session=? and book=? order by seq",
                (session, int(num)),
            )
        )
    try:
        table = t.parse(body)
        headers, rows = table
        if not all(headers) or len(set(map(fold, headers))) != len(headers):
            return "Provide unique, nonempty column names."
        plan = direct(table, q)
        kind = "Calculated"
        if not plan:
            if len(headers) > 24 or len(rows) > 1000 or len(q) > 500:
                return "For large tables use a named operation, e.g. sum Profit where Region = West."
            plan = t.solve(table, q)
            kind = "Estimated interpretation"
    except (ValueError, csv.Error) as exc:
        return str(exc)
    sample = ", ".join(map(str, plan.rows[:10])) or "none"
    if len(plan.rows) > 10:
        sample += f" … ({len(plan.rows)} total)"
    values = "; ".join(plan.values[:20])
    if len(plan.values) > 20:
        values += f" … ({len(plan.values)} distinct values)"
    return f'{values}\n{kind}: {plan.operation} → {plan.column or "rows"}\n[{row[0]} · book {num} · data rows {sample}]'
