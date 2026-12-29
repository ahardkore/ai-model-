"""Parse numeric assertions as data, without executing TypeScript."""

import ast, hashlib, math, json, re, sys, tarfile, subprocess, operator
from pathlib import Path
from collections import Counter
from benchmark09 import tally
import science07, stem07

REV = "3de065f71126eb0c1d82f9f154d309012fcdf8ee"
SHA = "eb9ff2e75afdc137875b5f2871ac58ae86771b5175560ba05a17a5b4dd91819e"
OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
}


def number(text):
    def visit(n):
        if isinstance(n, ast.Constant) and type(n.value) in (int, float):
            return float(n.value)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            return -visit(n.operand)
        if isinstance(n, ast.BinOp) and type(n.op) in OPS:
            return OPS[type(n.op)](visit(n.left), visit(n.right))
        raise ValueError(text)

    return visit(
        ast.parse(text.strip().replace("Math.PI", str(math.pi)), mode="eval").body
    )


def run(path, baseline):
    if not path.exists():
        subprocess.run(
            [
                "curl",
                "-fsSL",
                f"https://codeload.github.com/convert-units/convert-units/tar.gz/{REV}",
                "-o",
                str(path),
            ],
            check=True,
        timeout=900,
        )
    if hashlib.sha256(path.read_bytes()).hexdigest() != SHA:
        raise ValueError("source changed")
    groups = {}
    total = Counter()
    skipped = Counter()
    seen = set()
    errors = []
    with tarfile.open(path) as tar:
        for member in tar:
            if (
                "/src/definitions/__tests__/" not in member.name
                or not member.name.endswith(".test.ts")
            ):
                continue
            task = Path(member.name).name.split(".")[0]
            data = tar.extractfile(member).read().decode()
            if task in (
                "digital",
                "pieces",
                "each",
                "partsPer",
                "reactiveEnergy",
                "reactivePower",
                "length",
            ):
                skipped["outside_scope_or_previewed"] += data.count("expect(")
                continue
            for block in data.split("expect(")[1:]:
                raw = "".join(block.split(";")[0].split()).replace('"', "'")
                m = re.fullmatch(
                    r"convert\((.+?)\)\.from\('([^']+)'\)\.to\('([^']+)'\)\)\.to(?:Be|Equal|BeCloseTo)\((.+?)\)",
                    raw,
                )
                if not m:
                    skipped["format"] += 1
                    continue
                value, a, b, target = m.groups()
                if a == b:
                    skipped["identity"] += 1
                    continue
                try:
                    x = number(value)
                    y = number(target.split(",")[0])
                except (SyntaxError, ValueError):
                    skipped["nonliteral"] += 1
                    continue
                q = f"{x} {a} to {b}"
                if q in seen:
                    skipped["duplicate"] += 1
                    continue
                seen.add(q)
                hits = []
                for fn in (baseline, science07.convert):
                    try:
                        out = float(fn(stem07.translate("/convert " + q)[1]).split()[0])
                    except Exception:
                        out = None
                    hits.append(
                        out is not None
                        and math.isclose(out, y, rel_tol=0.001, abs_tol=1e-9)
                    )
                for c in (groups.setdefault(task, Counter()), total):
                    tally(c, *hits)
                    c["attempts"] += int(out is not None)
                if not hits[1]:
                    errors.append(dict(query=q, expected=y, actual=out))
    return dict(
        total=total,
        excluded=skipped,
        groups=groups,
        errors=errors,
        sha256=hashlib.sha256(Path(science07.__file__).read_bytes()).hexdigest(),
    )


if __name__ == "__main__":
    import science_before26

    if (
        hashlib.sha256(Path(science_before26.__file__).read_bytes()).hexdigest()
        != "4b4e104e3136c217670c75be5e3d55146f7353d1cab94de49d89c9db53e0c90c"
    ):
        raise ValueError("baseline mismatch")
    print(json.dumps(run(Path(sys.argv[1]), science_before26.convert), indent=2))
