"""Retry only missing arithmetic programs, never overwrite a returned value."""

import arithmetic12, arithmetic35


def respond(engine, question):
    result = arithmetic12.predict(engine, question)
    source = "direct"
    if result is None:
        source = "worked-example retry"
        result = arithmetic35.predict(engine, question)
    if result is None:
        return "Neither solver returned usable arithmetic. Try /program."
    value, steps = result
    return f"Estimated answer: {value}\nInferred steps ({source}; check the interpretation):\n{steps}"


def replay(pairs):
    # False means an answer was returned but was incorrect. Only None retries.
    return dict(
        total=len(pairs),
        correct=sum((b if a is None else a) is True for a, b in pairs),
        retries=sum(a is None for a, b in pairs),
        recovered=sum(a is None and b is True for a, b in pairs),
        wrong_retry=sum(a is None and b is False for a, b in pairs),
        missing=sum(a is None and b is None for a, b in pairs),
    )
