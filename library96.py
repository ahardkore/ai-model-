"""Prefer a unique blind reading when the session has a hybrid index."""

import choice96, library84, library93


def choose(path, session, text):
    q, *opts = map(str.strip, text.split("|"))
    if (
        not q
        or not 2 <= len(opts) <= 8
        or not all(opts)
        or not library93.indexed(path, session)
    ):
        return library84.choose(path, session, text)
    try:
        baseline, choice = choice96.pair(path, session, q, opts)
    except (ImportError, FileNotFoundError):
        return library84.choose(path, session, text)
    i, row, quote = choice
    result = f"Suggested choice {i+1}: {opts[i]}"
    if row is None:
        return result + "\nCompact prediction only; no clear library match."
    name, num, seq, label, _ = row
    method = "Related text" if choice is baseline else "Reader match"
    return f"{result}\n{method} [{name} · book {num} · {label} #{seq}]\n“{quote}”"
