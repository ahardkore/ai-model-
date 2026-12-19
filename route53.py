"""Dispatch self-contained questions only when a specialist provides an answer."""

import re


def route(text, compare=None):
    if not text or text.startswith("/"):
        return None
    if "::" in text and text.count("|") >= 2:
        import bridge50, compare_docs52

        if bridge50.parse(text):
            return "Document comparison", (compare or compare_docs52.respond)(text)
    if m := re.fullmatch(
        r"(?:according to (?:the )?(?:army|military) manuals?|(?:army|military) manuals?)[:,]\s*(.+)",
        text,
        re.I,
    ):
        import manual45

        return "Manual QA", manual45.respond(m[1])
    parts = re.split(
        r"\s*\|\s*|(?<=\.)\s+(?=(?:where|what|is|does)\s)", text, flags=re.I
    )
    if len(parts) > 1:
        import track24, logic25

        story = " ".join(parts[:-1])
        q = parts[-1]
        if hit := track24.solve(story, q):
            return "Location tracker", hit[0] + " · Location history: " + " → ".join(
                hit[1]
            )
        if hit := logic25.solve(story, q):
            return "Structured logic", " · ".join(hit)
    if re.search(
        r"\b(?:capital|capitals|currenc(?:y|ies)|languages?|border[s]?|region|subregion|iso code|official name)\b",
        text,
        re.I,
    ):
        import geo32

        if geo32.lookup(text):
            return "Geography", geo32.respond(text)
    if re.fullmatch(
        r"(?i)(?:when|what year|in what year|where) (?:was|did) .+ (?:born|die)\??",
        text,
    ):
        import bio31

        if bio31.bio30.lookup(text) or bio31.lookup(text):
            return "Biography", bio31.respond(text)
    if "=" in text and re.fullmatch(r"[\d x.+*/()=-]+", text):
        import equation41

        try:
            return "Linear equation", equation41.solve(text)
        except (ValueError, SyntaxError, ArithmeticError, RecursionError):
            pass
    return None
