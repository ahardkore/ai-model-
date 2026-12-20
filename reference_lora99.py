"""Use a related NQ training example or prose, never substitute its answer as a lookup."""

from pathlib import Path
import re
import context99, related99, packs08, qwen09


def qualifiers(text):
    words = re.findall(r"\w+", text.casefold())
    terms = {
        "son",
        "daughter",
        "father",
        "mother",
        "brother",
        "sister",
        "husband",
        "wife",
        "first",
        "last",
        "second",
        "third",
        "youngest",
        "oldest",
        "before",
        "after",
    }
    return {w for w in words if w in terms or re.fullmatch(r"(?:1\d{3}|20\d{2})", w)}


def example(path, q):
    if not Path(path).is_file():
        return
    try:
        with packs08.connect(path) as db:
            if not db.execute("SELECT 1 FROM packs WHERE name='nq'").fetchone():
                return
            result = related99.lookup(db, q)
            if result and result[2] >= -2 and qualifiers(q) == qualifiers(result[0]):
                return result
    except (FileNotFoundError, ImportError):
        return


def prepare(engine, path, prompt):
    q = prompt[-1]["content"]
    if not re.fullmatch(r"(?:who|what|when|where|which|how) .{1,218}\?", q, re.I):
        return prompt, None
    hit = example(path, q)
    if hit:
        augmented = related99.augment(prompt, hit)
        note = f"Related example · NQ-Open training data (not verification)\n{hit[0]} → {hit[1]}"
    else:
        ref = context99.retrieve(q, limit=800)
        if not ref:
            return prompt, None
        augmented = context99.augment(prompt, ref)
        title, source, body = ref
        note = f"Reference consulted: {title} · {source}\n“{body}”"
    ids = engine.tokenize(
        qwen09.prompt(augmented).encode(), add_bos=False, special=True
    )
    if len(ids) + 192 > engine.n_ctx():
        return prompt, None
    return augmented, note
