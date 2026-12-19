"""Optional CPU contextual reader with overlapping WordPiece windows."""

from functools import lru_cache
from threading import Lock
import numpy as np
from fetch20 import ROOT, MODEL, verify


class Reader:
    def __init__(self):
        from tokenizers import BertWordPieceTokenizer
        from tflite_runtime.interpreter import Interpreter

        verify(ROOT)
        self.lock = Lock()
        self.tokenizer = BertWordPieceTokenizer(str(ROOT / "vocab.txt"), lowercase=True)
        self.net = Interpreter(model_path=str(ROOT / MODEL), num_threads=2)
        self.net.allocate_tensors()
        self.ids = {
            x["name"]: x["index"]
            for x in self.net.get_input_details() + self.net.get_output_details()
        }

    def infer(self, q, context):
        ids = [101] + q + [102] + context + [102]
        n = len(ids)
        offset = len(q) + 2
        with self.lock:
            for name, values in [
                ("input_ids", ids),
                ("input_mask", [1] * n),
                ("segment_ids", [0] * offset + [1] * (n - offset)),
            ]:
                self.net.set_tensor(
                    self.ids[name], np.array([values + [0] * (384 - n)], dtype=np.int32)
                )
            self.net.invoke()
            return tuple(
                self.net.get_tensor(self.ids[key])[0, offset : n - 1]
                for key in ("start_logits", "end_logits")
            )

    def scored(self, body, question):
        q = self.tokenizer.encode(question, add_special_tokens=False).ids[:64]
        doc = self.tokenizer.encode(body, add_special_tokens=False)
        tokens = doc.ids
        offsets = doc.offsets
        if not q or not tokens:
            raise ValueError("Enter a passage and a question")
        size = 381 - len(q)
        best = (-np.inf, 0, 0)
        for base in range(0, len(tokens), size - 64):
            start, end = self.infer(q, tokens[base : base + size])
            n = len(start)
            for d in range(min(30, n)):
                scores = start[: n - d] + end[d:]
                i = int(scores.argmax())
                best = max(best, (float(scores[i]), base + i, base + i + d))
            if base + size >= len(tokens):
                break
        score, i, j = best
        a, b = offsets[i][0], offsets[j][1]
        return score, body[a:b], body[max(0, a - 100) : b + 100].strip()

    def select(self, body, question):
        return self.scored(body, question)[1:]


@lru_cache(1)
def load():
    return Reader()


def respond(text):
    body, _, q = text.rpartition("|")
    if not body.strip() or not q.strip():
        return "Use /extract20 passage | question"
    if len(text) > 32768:
        return "Shorten the passage to 32768 characters."
    try:
        net = load()
    except (ImportError, FileNotFoundError):
        return "Install the optional reader dependencies and run python fetch20.py. See releases/v0.20/README.md."
    value, quote = net.select(body.strip(), q.strip())
    return f"{value} — “{quote}”"
