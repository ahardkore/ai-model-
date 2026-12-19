"""Paired accuracy audit. Exit nonzero in check mode unless all gates pass."""

import argparse, hashlib, json, math, re
from pathlib import Path
from collections import Counter

ROOT = Path(__file__).resolve().parent / "releases"
TARGETS = {
    "reading": 85,
    "facts": 75,
    "capitals": 75,
    "calculation": 98,
    "word": 75,
    "science": 80,
    "units": 80,
    "logic": 80,
    "choice": 80,
    "multi": 75,
    "manual": 90,
    "citation": 95,
    "commands": 98,
}


def audit(row, target, blind=False):
    n, a, b, f, l = [row[k] for k in ("total", "old", "new", "fixed", "regressed")]
    attempts = row.get("attempts")
    if (
        not all(type(v) == int and v >= 0 for v in (n, a, b, f, l))
        or not n
        or a + f > n
        or l > a
        or b != a + f - l
    ):
        raise ValueError("Invalid paired counts")
    if attempts is not None and (type(attempts) != int or not b <= attempts <= n):
        raise ValueError("Invalid attempts")
    p = b / n
    z = 1.96
    d = 1 + z * z / n
    mid = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    reasons = []
    if not blind:
        reasons.append("not independent")
    if mid - half < target / 100:
        reasons.append("lower confidence bound below target")
    if b < a:
        reasons.append("net regression")
    return dict(
        total=n,
        baseline=a,
        correct=b,
        fixed=f,
        lost=l,
        wrong=None if attempts is None else attempts - b,
        unanswered=None if attempts is None else n - attempts,
        accuracy=p,
        wilson95=[max(0, mid - half), min(1, mid + half)],
        retention=(a - l) / a if a else None,
        target_percent=target,
        blocked=reasons,
    )


def norm(s):
    return " ".join(re.findall(r"\w+", re.sub(r"\b(a|an|the)\b", " ", s.casefold())))


def exam():
    import gzip, manuals21, extract19, mobile20

    data = json.loads(gzip.decompress(manuals21.DATA.read_bytes()))
    path = ROOT / "v0.22/exam.json"
    cases = json.loads(path.read_bytes())
    seen = set()
    scores = Counter()
    details = []
    from benchmark09 import tally

    net = mobile20.load()
    for i, q, *answers in cases:
        manual, body, split = data[i - 1]
        key = norm(q)
        if (
            i < 1
            or split != "valid"
            or not key
            or key in seen
            or not answers
            or not all(norm(a) and norm(a) in norm(body) for a in answers)
        ):
            raise ValueError(q)
        seen.add(key)
        gold = set(map(norm, answers))
        ids = [
            int(x)
            for x in re.findall(
                r"^FM [\d-]+ · excerpt (\d+)$", manuals21.respond(q), re.M
            )
        ]
        old = extract19.select(body, q)[0]
        new = net.select(body, q)[0]
        guess = net.select(data[ids[0] - 1][1], q)[0] if ids else ""
        tally(scores, norm(old) in gold, norm(new) in gold)
        scores["attempts"] += bool(new.strip())
        scores["source_first"] += ids[:1] == [i]
        scores["source_top2"] += i in ids
        scores["retrieved_answer"] += norm(guess) in gold
        details.append(
            dict(
                id=i,
                manual=manual,
                returned=ids,
                grove=old,
                mobile=new,
                retrieved=guess,
            )
        )
    return dict(
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        scores=scores,
        details=details,
    )


def report():
    rows = {}

    def add(name, task, path, *keys, independent=False):
        data = json.loads((ROOT / path).read_bytes())
        for key in keys:
            data = data[key]
        if task == "choice":
            data = sum((Counter(r) for r in data.values()), Counter())
        rows[name] = dict(
            task=task, source=path, **audit(data, TARGETS[task], blind=independent)
        )

    add(
        "Exact decimal arithmetic",
        "calculation",
        "v0.23/calculation.json",
        "holdout",
        "scores",
        independent=True,
    )
    add(
        "Controlled English logic (bAbI)",
        "logic",
        "v0.25/logic.json",
        "total",
        independent=True,
    )
    add(
        "Physical unit conversions (frozen)",
        "units",
        "v0.26/frozen.json",
        "total",
        independent=True,
    )
    add("Physical unit conversions (retest)", "units", "v0.26/units.json", "total")
    add(
        "CLINC150 intent recognition",
        "commands",
        "v0.27/intents.json",
        "scores",
        "all",
        independent=True,
    )
    add(
        "12 utility intents",
        "commands",
        "v0.27/intents.json",
        "scores",
        "utilities",
        independent=True,
    )
    add("Intent · clean retest", "commands", "v0.34/recovery.json", "clean")
    add("Intent · swapped letters", "commands", "v0.34/recovery.json", "noisy")
    add("Location tracking (synthetic)", "reading", "v0.24/tracking.json", "total")
    add("Grove v0.19", "reading", "v0.19/reading.json", "dev")
    add("MobileBERT", "reading", "v0.20/reading.json", "results")
    add(
        "Capitals · English names",
        "capitals",
        "v0.32/results.json",
        "groups",
        "name",
        independent=True,
    )
    add(
        "Capitals · local names",
        "capitals",
        "v0.32/results.json",
        "groups",
        "native",
        independent=True,
    )
    add("Historical legislator birth years", "facts", "v0.30/years.json")
    add("Two-source legislator birth years", "facts", "v0.31/years.json")
    add("NQ dense transfer", "facts", "v0.28/facts.json")
    add("NQ transfer", "facts", "v0.15/facts.json")
    add("GSM8K", "word", "v0.12/math.json", "scores")
    add("Balanced choice", "choice", "v0.11/teacher.json", "scores")
    add("Hotpot supports", "multi", "v0.11/supports.json", "scores", "supports")
    add("Manual retrieval + reader", "manual", "v0.33/manual.json", "scores")
    add("Hybrid manual QA", "manual", "v0.42/answers.json", "scores")
    add("Evidence-weighted manual QA", "manual", "v0.43/manual.json", "scores")
    add("Frozen manual transfer (40 new)", "manual", "v0.44/results.json", "scores")
    add("Evidence-weighted SQuAD QA", "reading", "v0.43/wiki.json", "scores")
    add("Wikipedia retrieval + reader", "reading", "v0.33/wiki.json", "scores")
    add("Manual supplied passage", "manual", "v0.22/manual.json", "scores")
    return dict(
        results=rows,
        unassessed={
            k: v
            for k, v in TARGETS.items()
            if k not in {r["task"] for r in rows.values()}
        },
    )


def summary():
    data = report()
    lines = ["Accuracy audit · historical runs, not live model tests"]
    for name, r in data["results"].items():
        lo, hi = r["wilson95"]
        if not r["blocked"]:
            name += " [PASS]"
        lines.append(
            f"{name}: {r['correct']}/{r['total']} ({r['accuracy']:.1%}, 95% interval {lo:.1%}–{hi:.1%}); target {r['target_percent']}%; fixed {r['fixed']}, lost {r['lost']}"
        )
    m = json.loads((ROOT / "v0.22/manual.json").read_bytes())["scores"]
    lines.append(
        f"Original manual search: reference first {m['source_first']}/{m['total']}; MobileBERT on first result {m['retrieved_answer']}/{m['total']}."
    )
    lines.append("Not assessed here: " + ", ".join(data["unassessed"]))
    lines.append(
        "Overall release blocked: some categories lack independent passing results."
    )
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exam", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.exam:
        (ROOT / "v0.22/manual.json").write_text(json.dumps(exam(), indent=2) + "\n")
    result = report()
    print(json.dumps(result, indent=2))
    if args.check and (
        result["unassessed"] or any(r["blocked"] for r in result["results"].values())
    ):
        raise SystemExit(1)
