"""Abstract GSM8K training annotations into reusable expression trees."""

import ast, json, sys, hashlib, re
from collections import defaultdict
from fractions import Fraction
from pathlib import Path
import numpy as np
import word07, word09


def template(row, parsed):
    numbers = parsed[0]
    refs = {v: f"x{i}" for i, v in enumerate(numbers)}

    def compile_node(node):
        if isinstance(node, ast.Constant) and type(node.value) in (float, int):
            v = Fraction(str(node.value))
            if v in refs:
                return refs[v]
            if v in (1, 2, 3, 4, 5, 6, 7, 10, 12, 24, 30, 52, 60, 100, 365, 1000):
                return str(v)
            if 0 < v < 1 and v * 100 in refs:
                return refs[v * 100] + " 100 /"
        if isinstance(node, ast.BinOp):
            op = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/"}[type(node.op)]
            return f"{compile_node(node.left)} {compile_node(node.right)} {op}"
        raise ValueError("Not a supported quantity")

    gold = Fraction(row["answer"].split("#### ")[-1].strip().replace(",", ""))
    result = None
    for expr, value in re.findall(r"<<([^<>]+?)=([^<>]+)>>", row["answer"].replace(",", "")):
        try:
            code = compile_node(ast.parse(expr.strip(), mode="eval").body)
            if len(code.split()) > 39:
                continue
            ans = word09.calculate(code, numbers)
            if ans and ans[0] == Fraction(value.strip()):
                refs[ans[0]] = code
                if ans[0] == gold and all(f"x{i}" in code.split() for i in range(len(numbers))):
                    result = code
        except (SyntaxError, ValueError, KeyError, ZeroDivisionError):
            continue
    return result


def train(path):
    data = defaultdict(list)
    seen = set()
    for line in path.open():
        row = json.loads(line)
        q = row["question"]
        parsed = word09.parse(q)
        if q in seen:
            continue
        seen.add(q)
        if parsed and (code := template(row, parsed)):
            data[len(parsed[0])].append((word09.embedding(parsed), code))
    out = {}
    for n, rows in data.items():
        matrix, programs = zip(*rows)
        out[f"v{n}"] = np.rint(np.stack(matrix) * 127).astype("i1")
        out[f"p{n}"] = np.array(programs)
    np.savez_compressed(word09.MODEL, **out)
    return {n: len(v) for n, v in data.items()}, seen


def run(trainfile, testfile):
    counts, seen = train(trainfile)
    results = {}
    for i, (q, answer) in enumerate(word07.records(testfile)):
        if q in seen:
            raise ValueError("Train/test overlap")
        group = results.setdefault(
            "first1000" if i < 1000 else "remaining",
            dict(total=0, old=0, new=0, attempted=0, fixed=0, regressed=0),
        )
        old = word07.predict(q)
        new = word09.predict(q)
        a = bool(old and old[0] == answer)
        b = bool(new and new[0] == answer)
        group["total"] += 1
        group["attempted"] += int(bool(new))
        group["old"] += int(a)
        group["new"] += int(b)
        group["fixed"] += int(b and not a)
        group["regressed"] += int(a and not b)
    return dict(
        train_by_arity=counts,
        results=results,
        sha256={
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (trainfile, testfile, word09.MODEL)
        },
    )


if __name__ == "__main__":
    print(json.dumps(run(*map(Path, sys.argv[1:])), indent=2))
