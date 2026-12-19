"""Read the pinned v0.35 checkpoint without loading either inference engine."""

import json
from pathlib import Path
from accuracy22 import audit, TARGETS

RUN = "f5a94b9a2284c2b26635b3b43b490861da05420fa8b516c636d93dd102096a0b"
LOG = Path(__file__).resolve().parent / ".cache" / "math35" / (RUN + ".json")
TOTAL = 1319


def summarize(rows):
    if not isinstance(rows, dict):
        raise ValueError("Expected checkpoint mapping")
    old, new = "arithmetic12", "arithmetic35"
    pairs = []
    for key, row in rows.items():
        if (
            not isinstance(row, dict)
            or not 0 <= int(key) < TOTAL
            or str(int(key)) != key
            or set(row) - {old, new}
            or any(v is not None and type(v) != bool for v in row.values())
        ):
            raise ValueError("Invalid checkpoint row")
        if old in row and new in row:
            pairs.append((row[old], row[new]))
    n = len(pairs)
    lines = [
        f'GSM8K · {"complete" if n==TOTAL else "partial checkpoint"} · {n}/{TOTAL} paired questions',
        f"Predictions saved: /word {sum(old in r for r in rows.values())}, /word35 {sum(new in r for r in rows.values())}",
    ]
    if not n:
        return "\n".join(lines + ["No paired scores yet."])
    counts = dict(
        total=n,
        old=sum(bool(a) for a, b in pairs),
        new=sum(bool(b) for a, b in pairs),
        fixed=sum(bool(b) and not a for a, b in pairs),
        regressed=sum(bool(a) and not b for a, b in pairs),
        attempts=sum(b is not None for a, b in pairs),
    )
    result = audit(counts, TARGETS["word"])
    lines.extend(
        [
            f"Paired only: /word {counts['old']}/{n} · /word35 {counts['new']}/{n} ({result['accuracy']:.2%})",
            f"Fixed {result['fixed']} · lost {result['lost']} · unanswered {sum(a is None for a,b in pairs)} → {result['unanswered']} (counted as misses)",
        ]
    )
    from arithmetic36 import replay

    for label, order in [
        ("/word36", pairs),
        ("Reverse order", [(b, a) for a, b in pairs]),
    ]:
        retry = replay(order)
        lines.append(
            f"{label} replay: {retry['correct']}/{n} · {retry['retries']} retries: {retry['recovered']} correct, {retry['wrong_retry']} wrong, {retry['missing']} missing"
        )
    if n == TOTAL:
        lo, hi = result["wilson95"]
        lines.append(
            f"/word35 95% Wilson interval {lo:.2%}–{hi:.2%}. Reused data, not independent acceptance evidence."
        )
    else:
        lines.append("Provisional, not a final comparison.")
    return "\n".join(lines)


def summary(path=LOG):
    try:
        return summarize(json.loads(path.read_bytes()))
    except FileNotFoundError:
        return "No local GSM8K checkpoint. See releases/v0.35/README.md."
    except (ValueError, OSError):
        return "Cannot read the GSM8K checkpoint."


if __name__ == "__main__":
    print(summary())
