"""Relative evidence bands. No suppression or replacement of answers."""

import json
from pathlib import Path
from functools import lru_cache


@lru_cache(None)
def load():
    return json.loads(
        Path(__file__)
        .with_name("releases")
        .joinpath("v0.99-adapt/calibration.json")
        .read_text()
    )


def band(candidate):
    model = load()
    score = model["bias"] + sum(x * y for x, y in zip(model["weights"], candidate[1:], strict=False))
    return "stronger match" if score >= 1.5 else "tentative match"
