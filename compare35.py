"""Resumable paired evaluation. Keep checkpoints outside the source tree."""

import hashlib, json, random, sys
from collections import Counter
from pathlib import Path
import arithmetic12, arithmetic35, teacher11, word07
from benchmark09 import tally


def run(path, folder):
    data = list(word07.records(path))
    order = random.Random(1212).sample(range(len(data)), 64)
    rest = sorted(set(range(len(data))) - set(order))
    random.Random(35).shuffle(rest)
    order += rest
    digest = hashlib.sha256(
        path.read_bytes()
        + b"".join(
            Path(m.__file__).read_bytes()
            for m in (arithmetic12, arithmetic35, teacher11)
        )
    ).hexdigest()
    folder.mkdir(exist_ok=True, parents=True)
    log = folder / (digest + ".json")
    saved = json.loads(log.read_text()) if log.exists() else {}
    net = teacher11.load()
    for start, end in [(0, 64), (64, 256), (256, len(order))]:
        for offset in range(start, end, 8):
            batch = order[offset : min(offset + 8, end)]
            for method in (arithmetic35, arithmetic12):
                for i in batch:
                    row = saved.setdefault(str(i), {})
                    q, gold = data[i]
                    if method.__name__ in row:
                        continue
                    result = method.predict(net, q)
                    row[method.__name__] = (
                        None if result is None else bool(result[0] == gold)
                    )
                    tmp = log.with_suffix(".tmp")
                    tmp.write_text(json.dumps(saved))
                    tmp.replace(log)
            print(offset + len(batch), "paired questions", flush=True)
        scores = Counter()
        for i in order[start:end]:
            r = saved[str(i)]
            a, b = r["arithmetic12"], r["arithmetic35"]
            scores["attempts"] += int(b is not None)
            scores["old_attempts"] += int(a is not None)
            tally(scores, bool(a), bool(b))
        report = dict(start=start, end=end, digest=digest, scores=scores)
        print(report, flush=True)
        (folder / f"paired-{start}.json").write_text(
            json.dumps(report, indent=2) + "\n"
        )


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]))
