"""Select a quoted answer from a pasted passage or the current session's books."""

import re
import reliability99
import long99, multiread99


def split(text):
    match = re.fullmatch(
        r"(?:passage|context):\s*(.+?)\n\s*question:\s*(.+)", text, re.I | re.S
    )
    if match:
        return match[1].strip(), match[2].strip()
    return "", text.strip()


def answer(path, session, text):
    body, q = split(text)
    if not q or len(q) > 400 or len(body) > 32768 or q.startswith("/"):
        return
    if not body and not (
        q.endswith("?") or re.match(r"^(?:what|how|where|which|who|when|why) ", q, re.I)
    ):
        return
    label = ""
    try:
        if body:
            hit = long99.extract(q, body)
        else:
            status = {}
            rows = multiread99.retrieve(path, session, q, status=status)
            if not rows:
                return
            candidates = multiread99.read(q, rows)
            hit = multiread99.choose(candidates)
            if hit and status.get("indexed"):
                winner = next(c for c in candidates if c[0] is hit)
                label = " · " + reliability99.band(winner)
    except (FileNotFoundError, ImportError):
        return
    if hit:
        value, quote, (name, source, passage) = hit
        if value in quote and quote in passage:
            return f"{value}\nSuggested extract · {name} · {source}{label}\n“{quote}”"
