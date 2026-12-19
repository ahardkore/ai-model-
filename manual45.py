"""Phrase-aware retrieval and source-bound answer spans for manuals."""

import re
import evidence33, answer43


def manual(q):
    terms = evidence33.evidence16.terms(q)
    if not terms:
        return []
    original = evidence33.manual(q, limit=12)
    phrases = [" ".join(terms[i : i + 3]) for i in range(len(terms) - 2)]
    if not phrases:
        return original
    query = " OR ".join(f'"{term}"' for term in phrases)
    row = (
        evidence33.manual_index()
        .execute(
            "select rowid,body,manual from sections where sections match ? order by rank limit 1",
            (query,),
        )
        .fetchone()
    )
    if row:
        i, body, name = row
        extra = (f"{name} · excerpt {i}", body)
        if extra not in original:
            return [extra] + original[:11]
    return original


def complete(q, answer, quote):
    if quote.count(answer) != 1:
        return answer
    before = quote.partition(answer)[0]
    if re.search(r"\b(publication|manual|regulation|document)\b", q, re.I):
        citation = re.search(r"\b[A-Z]{2,6} \d+(?:[-.]\d+)+,\s+$", before)
        if citation:
            return citation[0] + answer
    if re.match(r"what (?:determines|defines|governs|dictates)\b", q, re.I):
        return re.sub(r"^according to\s+", "", answer, flags=re.I)
    return answer


def predict(net, q):
    rows = manual(q)
    _, hit = answer43.compare(net, q, rows)
    if not hit:
        return None
    _, answer, quote, source, _ = hit
    body = dict(rows)[source]
    label = re.match(r"^(?:[A-Z]|\d+)-\d+\.\s+", body)
    if label and answer.rstrip(".") == label[0].strip().rstrip("."):
        _, answer, quote = net.scored(body[label.end() :], q)
    return complete(q, answer, quote), quote, source


def respond(q):
    try:
        net = evidence33.mobile20.load()
    except (FileNotFoundError, ImportError):
        return "Install the optional MobileBERT reader per releases/v0.20/README.md."
    hit = predict(net, q)
    if not hit:
        return "No answer found."
    answer, quote, source = hit
    return f"Suggested answer: {answer}\n{source}\n“{quote}”"
