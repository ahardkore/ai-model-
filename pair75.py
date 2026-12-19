"""Joint support selection: title matches, inter-document links and pair relevance."""

from itertools import combinations
import re
import bridge50 as m, cross74


def features(q, docs):
    query = m.content(q)
    titles = [m.content(re.sub(r"\s*\([^()]*\)$", "", t)) for t, _ in docs]
    bodies = [m.content(b) for _, b in docs]
    mentioned = [int(m.contains(t, query)) for t in titles]
    base = m.select(q, docs)

    def link(i, j):
        return int(titles[i] != titles[j] and m.contains(titles[j], bodies[i]))

    texts = [t + ": " + b for t, b in docs]
    single = cross74.scores(q, texts)
    order = sorted(
        range(len(docs)),
        key=lambda i: (mentioned[i], i == base[0], single[i]),
        reverse=True,
    )
    anchors = set(order[:2])
    pairs = [(i, j) for i, j in combinations(order, 2) if i in anchors]
    joint = cross74.scores(
        q, [texts[i][:740] + "\n" + texts[j][:740] for i, j in pairs]
    )
    return [
        (
            i,
            j,
            float(s),
            float(single[i] + single[j]),
            mentioned[i] + mentioned[j],
            max(link(i, j), link(j, i)),
            int(i in base) + int(j in base),
        )
        for (i, j), s in zip(pairs, joint)
    ]


def pick(rows, weights=(1, 0.25, 4, 5, 1)):
    return max(rows, key=lambda row: sum(x * w for x, w in zip(row[2:], weights)))[:2]
