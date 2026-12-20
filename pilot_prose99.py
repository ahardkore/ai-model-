import re, evidence97, expand99, sources98, cross74, book81, mobile20
from prose99 import INDEX


def pool(q):
    rows = []
    for path, n in [(evidence97.INDEX, 6), (expand99.INDEX, 5), (INDEX, 4)]:
        for title, body, source in evidence97.shortlist(q, path)[:n]:
            excerpt = sources98.excerpt(q, body, 520)
            if excerpt.strip():
                rows.append((title, excerpt, source, f"{title}: {excerpt}"))
    return list(dict.fromkeys(rows))


def search(q):
    rows = pool(q)
    if not rows:
        return [], None, None
    scores = cross74.scores(q, [row[-1] for row in rows])
    order = scores.argsort()[::-1]
    ranked = [rows[i] for i in order]
    hit = book81.read(mobile20.load(), q, ranked)
    return ranked, float(scores[rows.index(hit[2])]) if hit else None, hit


def answer(q):
    if (
        not INDEX.is_file()
        or not 8 <= len(q) <= 240
        or not re.match(
            r"^(who|what|which|where|when|how many|how much|in what|in which)\b",
            q,
            re.I,
        )
    ):
        return
    try:
        _, score, hit = search(q)
    except (FileNotFoundError, ImportError):
        return
    if hit and score >= 3:
        value, quote, row = hit
        return f"{value}\nSuggested extract · {row[0]} · {row[2]}\n“{quote}”"
