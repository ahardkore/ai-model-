"""Keep short noun phrases intact in manual answers."""

import re
import manual45, mobile20


def expand(question, answer, quote):
    if not answer or len(answer.split()) > 3:
        return answer
    head = re.match(
        r"(?:what|which) (?:(?:kind|type|sort) of )?(\w+)(?: (\w+))?", question, re.I
    )
    for match in re.finditer(r"(?<!\w)" + re.escape(answer) + r"(?!\w)", quote):
        tail = quote[match.end() :]
        if head:
            nouns = [head[1]]
            # Extend a partial two-word head only if its modifier was extracted.
            if (
                head[2]
                and answer.split()[-1].casefold() == head[1].casefold()
                and not head[1].lower().endswith("s")
                and not head[2].lower().endswith("s")
            ):
                nouns.append(head[2])
            for noun in nouns:
                if not noun or noun.lower() in {
                    "do",
                    "does",
                    "are",
                    "is",
                    "was",
                    "were",
                    "can",
                    "will",
                    "should",
                    "of",
                    "in",
                    "the",
                    "to",
                }:
                    continue
                m = re.match(r"\s+" + re.escape(noun) + r"\b", tail, re.I)
                if m:
                    return answer + m[0]
        m = re.match(
            r"\s+((?:regarding|concerning)\s+\w+)\b(?:\s+in the \w+)?", tail, re.I
        )
        if m and m[1].casefold() in question.casefold():
            return answer + m[0]
    return answer


def predict(net, q):
    hit = manual45.predict(net, q)
    if not hit:
        return None
    answer, quote, source = hit
    return expand(q, answer, quote), quote, source


def respond(q):
    try:
        net = mobile20.load()
    except (FileNotFoundError, ImportError):
        return "Install the optional MobileBERT reader per releases/v0.20/README.md."
    hit = predict(net, q)
    if not hit:
        return "No answer found."
    answer, quote, source = hit
    return f"Suggested answer: {answer}\n{source}\n“{quote}”"
