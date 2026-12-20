"""English questions about explicit dates, proleptic Gregorian calendar."""

import calendar, datetime, re


def date(text):
    text = re.sub(r"\b(\d{1,2})(?:st|nd|rd|th)\b", r"\1", text.replace(",", ""))
    for fmt in ("%Y-%m-%d", "%B %d %Y", "%d %B %Y", "%b %d %Y", "%d %b %Y"):
        try:
            return datetime.datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    raise ValueError


def answer(text):
    q = " ".join(text.casefold().split()).rstrip("?.")
    if len(q) > 180:
        return
    try:
        m = re.fullmatch(
            r"(?:what|which) (?:day(?: of the week)?|weekday) (?:was|is|will) (.+?)(?: be| fall on)?",
            q,
        )
        if m:
            return date(m[1]).strftime("%A")
        m = re.fullmatch(r"(?:is|was|will) (\d{4}) (?:be )?a leap year", q)
        if m and int(m[1]):
            return "Yes" if calendar.isleap(int(m[1])) else "No"
        m = re.fullmatch(
            r"how many (days|weeks) (?:are there |are |were there )?(?:between (.+) and (.+)|from (.+) to (.+))",
            q,
        )
        if m:
            days = abs((date(m[2] or m[4]) - date(m[3] or m[5])).days)
            if m[1] == "weeks":
                return f"{days//7} weeks, {days%7} days"
            return f"{days} days"
        m = re.fullmatch(
            r"(?:what (?:day|date) (?:is|was|will be)|calculate) (\d{1,7}) (days?|weeks?) (before|after|from) (.+)",
            q,
        )
        if m:
            delta = (
                int(m[1])
                * (7 if m[2].startswith("week") else 1)
                * (-1 if m[3] == "before" else 1)
            )
            return (date(m[4]) + datetime.timedelta(days=delta)).isoformat()
        m = re.fullmatch(
            r"how many days (?:are |were )?(?:there )?in ([a-z]+) (\d{4})", q
        )
        if m:
            d = date(m[1] + " 1 " + m[2])
            return str(calendar.monthrange(d.year, d.month)[1]) + " days"
    except (ValueError, OverflowError):
        return
