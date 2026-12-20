"""Order-invariant choice scoring with mirrored positions."""

import numpy as np
import teacher11


def predict(engine, q, options):
    order = sorted(
        range(len(options)), key=lambda i: (options[i].casefold(), options[i])
    )
    canonical = [options[i] for i in order]
    forward = teacher11.logits(engine, q, canonical)
    reverse = teacher11.logits(engine, q, canonical[::-1])[::-1]
    return order[int(np.argmax(forward + reverse))]


def choose(engine, text):
    q, *answers = map(str.strip, text.split("|"))
    if not q or not 2 <= len(answers) <= 8 or not all(answers):
        return "Use /stablechoice question | option A | option B (up to 8 options)"
    i = predict(engine, q, answers)
    return f"Experimental choice {i+1}: {answers[i]}"
