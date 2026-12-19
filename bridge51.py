"""Make title links visible to the extractive reader."""

import re
import bridge50


def link(q, docs, indices):
    a, b = indices
    for i, j in ((a, b), (b, a)):
        title = re.sub(r"\s*\([^()]*\)$", "", docs[j][0]).strip()
        tokens = bridge50.content(title)
        if (
            tokens
            and not bridge50.contains(tokens, bridge50.content(q))
            and bridge50.contains(tokens, bridge50.content(docs[i][1]))
        ):
            return i, j, title


def read(net, q, docs, indices, expand=False):
    pair = link(q, docs, indices) if expand else None
    if pair:
        i, j, title = pair
        indices = (i, j)
        q = q + " (Related entity: " + title + ")"
    context = "\n\n".join(f"{docs[i][0]}: {docs[i][1]}" for i in indices)
    return net.select(context, q)[0]


def focused(net, q, docs, pair):
    _, j, title = pair
    return net.select(docs[j][1], q + " (Related entity: " + title + ")")[0]


def respond(text):
    parsed = bridge50.parse(text)
    if parsed is None:
        return "Use /bridge51 question | title :: passage | title :: passage (2–16 documents)"
    q, docs = parsed
    indices = bridge50.select(q, docs)
    pair = link(q, docs, indices)
    try:
        import mobile20

        net = mobile20.load()
    except (ImportError, FileNotFoundError):
        return "Install the optional v0.20 MobileBERT reader for /bridge51."
    if pair:
        answer = focused(net, q, docs, pair)
        i, j, title = pair
        indices = (i, j)
        trace = f"Inferred link: {docs[i][0]} → {title}"
    else:
        answer = bridge50.read(net, q, docs, indices)
        trace = "Read both passages together."
    excerpts = []
    for i in indices:
        title, body = docs[i]
        start = max(0, body.find(answer) - 150)
        excerpts.append(f"{title} — {body[start:start+max(500,len(answer)+150)]}")
    return f"Suggested answer: {answer}\n{trace}\n" + "\n\n".join(excerpts)
