import sys, json, hashlib, yaml, random
from pathlib import Path
from collections import Counter
from datetime import date
import bio55, compare29


def run(path):
    if hashlib.sha256(path.read_bytes()).hexdigest() != compare29.SHA:
        raise ValueError("Reference mismatch")
    rows = yaml.load(path.read_bytes(), Loader=yaml.CSafeLoader)
    random.Random(55).shuffle(rows)
    seen = set()
    scores = Counter()
    for r in rows:
        title = r["id"].get("wikipedia")
        birthday = r.get("bio", {}).get("birthday")
        terms = r.get("terms")
        if not title or title in seen or not birthday or not terms:
            continue
        seen.add(title)
        start = date.fromisoformat(str(birthday))
        end = date.fromisoformat(str(terms[0]["start"]))
        gold = (
            end.year - start.year - int(end.strftime("%m%d") < start.strftime("%m%d"))
        )
        scores["total"] += 1
        q = "Who was " + title + "?"
        first = bio55.route(q, [])
        if first:
            scores["identified"] += 1
            hit = bio55.route(f"How old were they on {end}?", [(q, first[1])])
            scores["attempts"] += bool(hit)
            scores["correct"] += int(bool(hit and int(hit[1].split()[0]) == gold))
        if scores["total"] == 1000:
            break
    return scores


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
