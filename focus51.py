from compare51 import (
    Counter,
    bridge50,
    bridge51,
    compare50,
    mobile20,
    normalize,
    tally,
    json,
    sys,
    Path,
)


def run(path):
    net = mobile20.load()
    scores = Counter()
    for q, docs, gold, ref in compare50.cases(path):
        indices = bridge50.select(q, docs)
        pair = bridge51.link(q, docs, indices)
        old = bridge50.read(net, q, docs, indices)
        new = bridge51.focused(net, q, docs, pair) if pair else old
        tally(
            scores, normalize(old) == normalize(ref), normalize(new) == normalize(ref)
        )
        scores["focused"] += int(bool(pair))
        scores["attempts"] += bool(new)
    return scores


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
