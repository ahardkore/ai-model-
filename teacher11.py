"""Optional larger local ChatML backend for grounded answers and label scores."""

from fetch11 import MODEL

NAME = "Qwen2.5 Coder 1.5B · Q4"


def register(config):
    from importlib.util import find_spec

    if MODEL.is_file() and find_spec("llama_cpp"):
        config["models"].setdefault(NAME, str(MODEL))


def load():
    from llama_cpp import Llama

    return Llama(
        model_path=str(MODEL), n_ctx=2048, n_threads=2, n_threads_batch=2, verbose=False
    )


def prompt(messages):
    return (
        "".join(
            f"<|im_start|>{m['role']}\n{m['content']}<|im_end|>\n" for m in messages
        )
        + "<|im_start|>assistant\n"
    )


def complete(engine, messages, limit=192, stop=None, handoff=False):
    text = prompt(messages)
    tokens = engine.tokenize(text.encode(), add_bos=False, special=True)
    if len(tokens) + limit > engine.n_ctx():
        raise ValueError("Input exceeds context. Shorten the passages.")
    options = {'grove_handoff':True} if handoff else {}
    return engine(tokens, max_tokens=limit, temperature=0, stop=stop or ["<|im_end|>"], **options)[
        "choices"
    ][0]["text"].strip()


def logits(engine, q, answers):
    import numpy as np

    letters = "ABCDEFGH"[: len(answers)]
    ids = [engine.tokenize(c.encode(), add_bos=False) for c in letters]
    if not all(len(i) == 1 for i in ids):
        raise ValueError("Expected one token per label")
    lines = "\n".join(f"{letter}. {answer}" for letter, answer in zip(letters, answers, strict=False))
    content = f"Choose the correct answer. Reply only with the letter.\n{q}\n{lines}"
    tokens = engine.tokenize(
        prompt([dict(role="user", content=content)]).encode(),
        add_bos=False,
        special=True,
    )
    if len(tokens) > engine.n_ctx():
        raise ValueError("Question exceeds context")
    engine.reset()
    engine.eval(tokens)
    next_token = engine._ctx.get_logits()
    scores = np.array([next_token[i[0]] for i in ids])
    if not np.isfinite(scores).all() or not np.ptp(scores):
        raise RuntimeError("Invalid label logits")
    return scores


def choose(engine, text):
    q, *answers = map(str.strip, text.split("|"))
    if not q or not 2 <= len(answers) <= 8 or not all(answers):
        return "Use /choose question | option A | option B (up to 8 options)"
    i = int(logits(engine, q, answers).argmax())
    return f"Experimental choice {i+1}: {answers[i]}"


def synthesize(engine, question, passages):
    # Reserve equal token budgets rather than truncating away a later document.
    budget = (engine.n_ctx() - len(engine.tokenize(question.encode())) - 180) // len(
        passages
    )
    if budget < 10:
        raise ValueError("Question exceeds context")
    blocks = []
    for i, p in enumerate(passages, 1):
        ids = engine.tokenize(p.encode(), add_bos=False)[:budget]
        blocks.append(
            f"Passage {i}: " + engine.detokenize(ids).decode("utf8", "replace")
        )
    content = (
        "Use the passages to answer the question. Give only the short answer, no explanation or sentence.\n"
        + "\n".join(blocks)
        + "\nQuestion: "
        + question
        + "\nAnswer:"
    )
    return complete(
        engine, [dict(role="user", content=content)], 32, ["\n", "<|im_end|>"]
    )
