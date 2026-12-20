"""Second lexical search for rare facts with relevance scoring on shorter windows."""

import re, sqlite3
from contextlib import closing
import evidence97, evidence16, cross74, book81, mobile20, choice79


def search(q, path=evidence97.INDEX):
    initial = evidence97.shortlist(q, path)
    if not initial:
        return []
    terms = evidence16.terms(q)
    query = set(choice79.terms(q))
    with closing(sqlite3.connect(path)) as db:
        more = db.execute(
            """SELECT CAST(title AS TEXT),body,source FROM passages WHERE passages MATCH ? ORDER BY bm25(passages,0.05,1,0) LIMIT 80""",
            (" OR ".join('"' + w + '"' for w in terms),),
        ).fetchall()

    def window(row):
        t, b, s = row
        spans = [m for m in re.finditer(r"[^.!?]+[.!?]*", b) if m[0].strip()]
        if not spans:
            return 0, row

        def relevance(m):
            return len(set(choice79.terms(m[0])) & query)

        m = max(spans, key=relevance)
        if s.startswith("WordNet"):
            t = t.partition(", ")[0]
        return relevance(m), (t, b[max(0, m.start() - 100) : m.end() + 100].strip(), s)

    windows = [window(r) for r in dict.fromkeys(initial + more)]
    return list(
        dict.fromkeys(
            [r for _, r in windows[:8]]
            + [r for _, r in sorted(windows, key=lambda p: -p[0])[:16]]
        )
    )


def answer(q, rows):
    if not rows:
        return None, None
    texts = [f"{t}: {b}" for t, b, _ in rows]
    scores = cross74.scores(q, texts)
    ranked = [(*rows[i], texts[i]) for i in scores.argsort()[::-1]]
    hit = book81.read(mobile20.load(), q, ranked)
    if not hit:
        return None, None
    return hit, float(scores[texts.index(hit[2][-1])])
