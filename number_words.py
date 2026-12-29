"""Conservative normalization of English cardinal numbers through ninety-nine."""
import re

_SMALL = dict(zip(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(),
    range(20),
 strict=False))
_TENS = dict(zip("twenty thirty forty fifty sixty seventy eighty ninety".split(), range(20, 100, 10), strict=False))

_SCALE_NUMBER_RE = re.compile(
    r"\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)(?:[- ](?:one|two|three|four|five|six|seven|eight|nine))?\s+(?:hundred|thousand|million)(?:\s+and\s+(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)(?:[- ](?:one|two|three|four|five|six|seven|eight|nine))?)?\b",
    re.IGNORECASE,
)
_WORD_NUMBER_RE = re.compile(
    r"\b(?:(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)(?:[- ](?:one|two|three|four|five|six|seven|eight|nine))?|zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen)\b",
    re.IGNORECASE,
)


def normalize_number_words(text):
    """Normalize spelled cardinal integers 0–99; leave scale phrases untouched."""
    def replace(match):
        parts = match.group(0).casefold().replace("-", " ").split()
        value = _SMALL[parts[0]] if parts[0] in _SMALL else _TENS[parts[0]]
        if len(parts) == 2:
            value += _SMALL[parts[1]]
        return str(value)

    spans = [match.span() for match in _SCALE_NUMBER_RE.finditer(text)]
    out, cursor = [], 0
    for start, end in spans:
        out.append(_WORD_NUMBER_RE.sub(replace, text[cursor:start]))
        out.append(text[start:end])
        cursor = end
    out.append(_WORD_NUMBER_RE.sub(replace, text[cursor:]))
    return "".join(out)
