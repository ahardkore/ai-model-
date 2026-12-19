from collections import Counter
from pathlib import Path
import json, sys, compare24, compare25, route53, logic25, track24, geo32
from benchmark09 import tally


def run(folder, geo, nq):
    result = {}
    for name, tasks, solver in [
        ("Location tracker", compare24.TASKS, track24.solve),
        ("Structured logic", compare25.TASKS, logic25.solve),
    ]:
        c = Counter()
        result[name] = c
        for task in tasks:
            seen = {
                (b, q) for b, q, _ in compare24.examples(folder / (task + "_train.txt"))
            }
            for b, q, y in compare24.examples(folder / (task + "_test.txt")):
                if (b, q) in seen:
                    continue
                seen.add((b, q))
                direct = solver(b, q)
                hit = route53.route(b + " " + q)
                c["routed"] += int(bool(hit and hit[0] == name))
                tally(
                    c,
                    bool(direct and direct[0] == y),
                    bool(hit and hit[1].split(" · ")[0] == y),
                )
    for field in ("name", "native"):
        c = Counter()
        result[field] = c
        for r in json.loads(geo.read_bytes()).values():
            if not r.get(field) or not r.get("capital"):
                continue
            q = "What is the capital of " + r[field] + "?"
            gold = geo32.key(r["capital"])
            hit = route53.route(q)
            c["routed"] += int(bool(hit))
            tally(
                c,
                [geo32.key(v) for v in geo32.lookup(q)] == [gold],
                bool(hit and geo32.key(hit[1].partition(" — ")[0]) == gold),
            )
    result["nq_routes"] = Counter(
        (route53.route(json.loads(line)["question"]) or ("unchanged",))[0]
        for line in nq.read_text().splitlines()
    )
    return result


if __name__ == "__main__":
    print(json.dumps(run(*map(Path, sys.argv[1:])), indent=2))
