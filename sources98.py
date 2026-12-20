"""Show inspectable evidence instead of converting an uncertain passage into a claim."""

from urllib.parse import quote
import expand99, prose99
import evidence97, library47, cross74, evidence16


def ranked(q):
    rows = list(dict.fromkeys(evidence97.shortlist(q) + library47.lookup(q)[:4]))
    rows = expand99.candidates(q, rows)
    if prose99.INDEX.is_file():
        rows = list(dict.fromkeys(rows + evidence97.shortlist(q, prose99.INDEX)[:4]))
    if not rows:
        return []
    try:
        scores = cross74.scores(q, [f"{t}: {b}" for t, b, _ in rows])
        rows = [rows[i] for i in scores.argsort()[::-1]]
    except (FileNotFoundError, ImportError):
        pass
    return rows


def excerpt(q, body, limit=500):
    if len(body) <= limit:
        return body
    terms = set(evidence16.terms(q))
    starts = list(range(0, len(body) - limit, limit // 3)) + [len(body) - limit]
    i = max(
        starts,
        key=lambda k: len(terms.intersection(evidence16.words(body[k : k + limit]))),
    )
    return body[i : i + limit]


def respond(q):
    if not q:
        return "Use /sources followed by a question."
    if not evidence97.INDEX.exists():
        return "Build the offline reference index per releases/v0.98/README.md."
    results = []
    for t, b, s in displayed(ranked(q)):
        if s in ("Wikipedia", "SQuAD train"):
            s += " · https://en.wikipedia.org/wiki/" + quote(t.replace(" ", "_"))
        results.append(f"{t} — {s}\n“{excerpt(q,b)}”")
    return "\n\n".join(results) or "No matching reference text."


def displayed(rows):
    """Reserve the original three results; include the highest-ranked new excerpt."""

    def fresh(row):
        return row[2].startswith("Wikipedia contributors · CC BY-SA 4.0 · ")

    prior = [row for row in rows if not fresh(row)][:3]
    extra = [row for row in rows if fresh(row)][: max(1, 3 - len(prior))]
    return [row for row in rows if row in prior or row in extra]
