"""Open-book commands sharing the reconstructed paragraph index."""

import book81, mobile20, paragraph83, choice83


def select(db, session, q, book=None):
    return book81.read(mobile20.load(), q, paragraph83.candidates(db, session, q, book))


def respond(db, session, arg):
    num, _, q = arg.strip().partition(" ")
    if num.isdecimal() and q:
        book = int(num)
    else:
        book = None
        q = arg.strip()
    if not q:
        return "Use /readbooks [book number] question"
    try:
        hit = select(db, session, q, book)
    except (ImportError, FileNotFoundError):
        return "Install MobileBERT per releases/v0.20/README.md or use /findanswer."
    if not hit:
        return "No answer found in matching book text."
    v, quote, (name, num, seq, label, _) = hit
    return f"{v} [{name} · book {num} · {label} #{seq}] “{quote}”"


def choose(path, session, text):
    q, *options = map(str.strip, text.split("|"))
    if not q or not 2 <= len(options) <= 8 or not all(options):
        return "Use /bookchoice question | option A | option B (up to 8 options)"
    i, row, quote = choice83.select(path, session, q, options)
    answer = f"Suggested choice {i+1}: {options[i]}"
    if row is None:
        return answer + "\nCompact prediction only; no clear library match."
    name, num, seq, label, _ = row
    return f"{answer}\nRelated text [{name} · book {num} · {label} #{seq}]\n“{quote}”"
