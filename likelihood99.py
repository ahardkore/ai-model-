"""Score answer continuations directly, with no option labels or positions."""

import numpy as np


def logprob(logits, targets):
    chosen = logits[np.arange(len(targets)), targets]
    peak = logits.max(1)
    return chosen - peak - np.log(np.exp(logits - peak[:, None]).sum(1))


def score(engine, prompt, question, answer):
    prefix = engine.tokenize(
        prompt([dict(role="user", content=question)]).encode(),
        special=True,
        add_bos=False,
    )
    tokens = engine.tokenize(answer.encode(), add_bos=False)
    if not tokens or len(prefix) + len(tokens) > engine.n_ctx():
        raise ValueError("Invalid answer length")
    engine.reset()
    engine.eval(prefix + tokens[:-1])
    start = len(prefix) - 1
    return logprob(engine.scores[start : start + len(tokens)], tokens)
