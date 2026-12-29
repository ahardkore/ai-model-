"""Exact numeric accuracy, not floating-point context conformance."""

from collections import Counter
from fractions import Fraction as F
from pathlib import Path
import random, math, hashlib, re, subprocess, json, sys
import math07
from accuracy22 import audit, TARGETS

REV = "8d9b7ff6335160b58fdef6085d804b80d624f707"
HASHES = {
    "ddAdd": "cbe2fb6df9a317ce17c2765b2265af94fc55c9e4d266169adaf756473008b6e4",
    "ddDivide": "3fdcfba2d740fbde069695b979c5ea874fe44b2c1798942deb2e91c24a4e75d6",
    "ddMultiply": "793bb12817267238f230b36b020c1227e76e71a6830baba170878a44f70dce4f",
    "ddSubtract": "0de64a3c875c46cdbfc08aa2c915e5ba6f6e40961605dd840ac2d80d95414bae",
    "dqAdd": "c177a8be4d5c325db9c8357907b046bcf3160fe998192c81da2b3b756cc31ed7",
    "dqDivide": "e689e4eb4404c3e58229b4fb7b93eef39e2c5deaf757ed813023c20dd3eb09d4",
    "dqMultiply": "0cf9dd544e740aa467dde13541ad10c942600518cc436b1f5562bdf1be54a7d8",
    "dqSubtract": "922e49be8743f06c4b150a1fce409a53028fca4805e85a19be0f982d246d1ca3",
    "add": "c807ff5789d9236766419d5da5e6e2b07229a255f3bb5746169d3e1b00ddfc6a",
    "divide": "489bc96d1116a30f307df03858b93b9771b444ade53cd13799995d5883f92528",
    "multiply": "c7fe6fd25c1984823d905ce7a72eb1f5a8e80c79ec324b1c51cf6bb26ee59caf",
    "subtract": "2515e665e0c81f2555f9b19e72cff8e9344e7f2ba25a77d9b87a5c9f58bf0510",
}
NUM = re.compile(r"[+-]?(?:\d{1,64}(?:\.\d{0,64})?|\.\d{1,64})(?:e[+-]?\d{1,3})?", re.I)


def external(folder, counts, prefix=""):
    folder.mkdir(exist_ok=True, parents=True)
    for op, symbol in [
        ("add", "+"),
        ("subtract", "-"),
        ("multiply", "*"),
        ("divide", "/"),
    ]:
        key = prefix + op.title() if prefix else op
        path = folder / (key + ".decTest")
        if not path.exists():
            subprocess.run(
                [
                    "curl",
                    "-fsSL",
                    "-H",
                    "Accept: application/vnd.github.raw+json",
                    f"https://api.github.com/repos/python/cpython/contents/Lib/test/decimaltestdata/{path.name}?ref={REV}",
                    "-o",
                    str(path),
                ],
                check=True,
            timeout=900,
            )
        if hashlib.sha256(path.read_bytes()).hexdigest() != HASHES[key]:
            raise ValueError("Source mismatch")
        for line in path.read_text(encoding="latin1").splitlines():
            fields = line.split("--")[0].replace("'", "").split()
            if len(fields) < 6 or fields[1].lower() != op or fields[4] != "->":
                continue
            _, _, a, b, _, y, *flags = fields
            if not all(NUM.fullmatch(v) for v in (a, b, y)) or any(
                f.lower() not in ("rounded", "subnormal", "clamped") for f in flags
            ):
                counts["outside_exact_domain"] += 1
                continue
            yield op, f"({a}){symbol}({b})", F(y)


def generated(seed):
    r = random.Random(seed)
    for _ in range(125):
        a, b, c, d = [r.randint(1, 999) for _ in range(4)]
        yield "fractions", f"({a}/{b}-{c}/{d})/({a}+{c})", (F(a, b) - F(c, d)) / (a + c)
        yield "percent", f"{a}.{b:03d}% of {c}", F((1000 * a + b) * c, 100000)
        yield "powers", f"(-{a})^3 + {b}^2 - {c}", -(a**3) + b * b - c
        yield "implicit", f"({a}-{b})({c}+{d})", (a - b) * (c + d)
        yield "det", f"det {a},{b};{c},{d}", a * d - b * c
        yield "mean", f"mean {a},{b},{c},{d}", F(a + b + c + d, 4)
        yield "choose", f"choose {a%80+20},{b%20}", math.comb(a % 80 + 20, b % 20)
        yield "roots", f"sqrt({a*a}) × {b} ÷ {c}", F(a * b, c)


def score(cases, baseline, independent=False):
    seen = set()
    groups = {}
    total = Counter()
    errors = []
    for name, q, y in cases:
        if q in seen:
            continue
        seen.add(q)
        hits = []
        for fn in (baseline, math07.calculate):
            try:
                value = F(fn(q))
            except Exception:
                value = None
            hits.append(value == y)
        old, new = hits
        for row in (total, groups.setdefault(name, Counter())):
            row.update(
                dict(
                    total=1,
                    old=int(old),
                    new=int(new),
                    fixed=int(new and not old),
                    regressed=int(old and not new),
                    attempts=int(value is not None),
                )
            )
        if not new:
            errors.append(q)
    return dict(
        scores=total,
        groups=groups,
        errors=errors,
        audit=audit(total, TARGETS["calculation"], blind=independent),
    )


if __name__ == "__main__":
    import math_before23

    if (
        hashlib.sha256(Path(math_before23.__file__).read_bytes()).hexdigest()
        != "986e8f6c1a668425ebb972dd5465abeb3dcf76880c1c61c0558f9f415d0ea940"
    ):
        raise ValueError("Wrong comparison baseline")
    counts = Counter()
    seed = int(sys.argv[2])
    original = list(external(Path(sys.argv[1]), counts))
    seen = {q for _, q, _ in original}
    holdout = []
    for prefix in ("dd", "dq"):
        for example in external(Path(sys.argv[1]), counts, prefix):
            if example[1] not in seen:
                holdout.append(example)
            else:
                counts["overlap"] += 1
    result = dict(
        holdout=score(holdout, math_before23.calculate, True),
        seed=seed,
        external=score(original, math_before23.calculate),
        generated=score(generated(seed), math_before23.calculate),
        exclusions=counts,
    )
    print(json.dumps(result, indent=2))
