"""Local-tools Reference QA. Report provenance, not an invented explanation."""

from pathlib import Path
import re
import packs08, related99, reference_lora99, expand99, evidence97, cross74, multiread99


def example(path, q):
    if Path(path).is_file():
        try:
            with packs08.connect(path) as db:
                if db.execute("SELECT 1 FROM packs WHERE name='nq'").fetchone():
                    return related99.lookup(db, q)
        except (ImportError, FileNotFoundError):
            return None


def prose(q):
    rows = expand99.candidates(q, evidence97.shortlist(q))
    # Optional local Wikipedia text index (JSONL/XML/Parquet/CoDEx); never required.
    try:
        import wikipedia99
        if wikipedia99.INDEX.is_file():
            rows = list(dict.fromkeys(rows + wikipedia99.shortlist(q, limit=8)))
    except (ImportError, FileNotFoundError):
        pass
    if not rows:
        return
    passages = [(title, src, f"{title}: {body}") for title, body, src in rows]
    scores = cross74.scores(q, [r[-1] for r in passages])
    ranked = [(float(scores[i]), passages[i]) for i in scores.argsort()[::-1][:3]]
    choices = multiread99.read(q, ranked)
    if choices:
        hit, score, confidence, reader = max(choices, key=lambda c: c[1] + 0.4 * c[3])
        value, quote, (title, source, full) = hit
        if value in quote and quote in full:
            import verify99
            support = verify99.estimate(q, value, quote)
            result = (value, f"{title} · {source}\n“{quote}”", score, reader, confidence, support)
            # Never expose raw span-reader guesses through the public prose API.
            return result if supported(result) else None


def supported(hit):
    """Apply the production abstention policy to a passage-reader result."""
    return bool(
        hit
        and len(hit) > 5
        and hit[2] >= 3
        and hit[4] >= 1.5
        and hit[5] >= 0.5
    )


def answer(path, q):
    if not re.fullmatch(r"(?:what|which|when|where|who|how) .{1,218}\??", q, re.I):
        return
    hit = example(path, q)
    aligned = hit and reference_lora99.qualifiers(q) == reference_lora99.qualifiers(
        hit[0]
    )
    if not aligned or hit[2] < -2:
        try:
            span = prose(q)
        except (ImportError, FileNotFoundError):
            span = None
        if supported(span) and (not aligned or hit[2] < -4 or span[2] >= 3):
            return f"{span[0]}\n\nSuggested extract · {span[1]}"
    if aligned:
        label = "Close" if hit[2] >= 0 else "Tentative"
        return f"{hit[1]}\n\n{label} analogy · NQ-Open training question (not verification)\n{hit[0]}"
