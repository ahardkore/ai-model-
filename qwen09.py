"""Qwen3 optional local backend; use its non-thinking ChatML template."""

from fetch09 import QWEN

NAME = "Qwen3 0.6B · Q4"


def load():
    from llama_cpp import Llama

    return Llama(model_path=str(QWEN), n_threads=2, n_threads_batch=2, n_ctx=2048, verbose=False)


def prompt(messages):
    return (
        "".join("<|im_start|>" + m["role"] + "\n" + m["content"] + "<|im_end|>\n" for m in messages)
        + "<|im_start|>assistant\n<think>\n\n</think>\n\n"
    )


def complete(engine, messages, limit=192, handoff=False):
    options = {'grove_handoff':True} if handoff else {}
    return engine(prompt(messages), max_tokens=limit, temperature=0, stop=["<|im_end|>"], **options)[
        "choices"
    ][0]["text"].strip()


def question_prompt(q, answers):
    labels = "ABCDEFGH"[: len(answers)]
    lines = "\n".join(f"{letter}. {a}" for letter, a in zip(labels, answers, strict=False))
    return prompt(
        [
            dict(
                role="user",
                content=f"Choose the correct answer. Reply only with the letter.\n{q}\n{lines}",
            )
        ]
    )


def predict(engine, q, answers):
    import numpy as np

    ids = [engine.tokenize(c.encode(), add_bos=False) for c in "ABCDEFGH"[: len(answers)]]
    if not all(len(i) == 1 for i in ids):
        raise ValueError("Expected one token per label")
    prompt = question_prompt(q, answers)
    tokens = engine.tokenize(prompt.encode(), add_bos=False, special=True)
    if len(tokens) > engine.n_ctx():
        raise ValueError("Question exceeds context")
    engine.reset()
    engine.eval(tokens)
    # llama-cpp-python 0.3.16 does not populate .scores without logits_all.
    next_token = engine._ctx.get_logits()
    logits = np.array([next_token[i[0]] for i in ids])
    if not np.isfinite(logits).all() or not np.ptp(logits):
        raise RuntimeError("Missing next-token logits")
    return int(np.argmax(logits))


def choose(engine, text):
    q, *answers = map(str.strip, text.split("|"))
    if not q or not 2 <= len(answers) <= 8 or not all(answers):
        return "Use /choose question | option A | option B (up to 8 options)"
    i = predict(engine, q, answers)
    return f"Experimental choice {i+1}: {answers[i]}"


def register(config):
    from importlib.util import find_spec

    if QWEN.is_file() and find_spec("llama_cpp"):
        config["models"].setdefault(NAME, str(QWEN))
