"""Rank continuous, verbatim sections before reading long pasted documents."""

import re
import cross74, multiread99, adapt99


def sections(body):
    for part in re.split(r"\n\s*\n", body):
        part = part.strip()
        while len(part) > 1350:
            cut = (
                max(part.rfind(mark, 700, 1350) for mark in (". ", "! ", "? ", "\n"))
                + 1
            )
            if not cut:
                cut = part.rfind(" ", 700, 1350)
                if cut < 0:
                    cut = 1350
            yield part[:cut].strip()
            part = part[cut - 160 :].strip()
        if part:
            yield part


def extract(q, body):
    name = "Pasted passage"
    if len(body) > 1500:
        parts = list(sections(body))
        if 1 < len(parts) <= 64:
            try:
                scores = cross74.scores(q, parts)
            except (ImportError, FileNotFoundError):
                pass
            else:
                rows = [
                    (float(scores[i]), (name, f"section {i+1}", parts[i]))
                    for i in scores.argsort()[::-1][:3]
                ]
                hit = multiread99.choose(multiread99.read(q, rows))
                if hit:
                    return hit
    return adapt99.select(adapt99.candidates(q, [(name, "this message", body)]))
