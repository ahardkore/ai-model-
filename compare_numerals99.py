import roman, random, json, tempfile
from pathlib import Path
from collections import Counter, defaultdict
from unittest.mock import patch
from assistant import Assistant
import numerals99


def run():
    scores = defaultdict(Counter)
    rng = random.Random(999)
    for n in range(1, 4000):
        ref = roman.toRoman(n)
        c = scores["exhaustive"]
        c["total"] += 1
        c["both"] += numerals99.number(ref) == n and numerals99.roman(n) == ref
    with tempfile.TemporaryDirectory() as d:
        app = Assistant(
            dict(profiles={"Default": ""}, index=False, packs_db=Path(d) / "packs.db"),
            Path(d) / "db",
        )
        for i, n in enumerate(rng.sample(range(1, 4000), 150)):
            ref = roman.toRoman(n)
            for key, q, a in [
                ("roman", f"What is {n} in Roman numerals?", ref),
                (
                    "decimal",
                    f"What number does the Roman numeral {ref} represent?",
                    str(n),
                ),
                (
                    "hex",
                    f"Convert {bin(n)[2:]} from binary to hexadecimal",
                    hex(n)[2:].upper(),
                ),
                ("binary", f"What is {n} in binary?", bin(n)[2:]),
            ]:

                def ask(tag):
                    return app.ask(q, key + str(i) + tag, "Local tools", "Default")[
                        1
                    ].splitlines()[0]

                with patch("numerals99.answer", return_value=None):
                    before = ask("before")
                c = scores[key]
                c["total"] += 1
                c["before"] += before == a
                c["after"] += ask("after") == a
    return scores


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
