"""Frozen four-axis, model-only evaluation. Never register candidate models."""

from pathlib import Path
from collections import Counter
import json, sys, random, re, time, hashlib
from train06 import normalize, metrics
from compare89 import PROFILE
import fetch11

PHI = "3ef532675b6684b28e0a1a0dca8b3bf4132673bf2294b7d87b41b1d64bb03bca"
HISTORY = "691168a2f45ea8c1933d95118389adb0d41c9e43228c17585f8acf48c28aff43"


def verify(path, digest):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError("Unexpected file: " + str(path))


def facts(path):
    verify(path, HISTORY)
    pool = {}
    for row in json.loads(path.read_bytes()):
        q = row["question"].strip()
        a = row["answer"].strip()
        if (
            not re.match("^(what|who|when|where|how) ", q, re.I)
            or not q.endswith("?")
            or len(q) > 170
            or not 1 <= len(normalize(a).split()) <= 4
            or re.search(r"\b(following|these|listed|except|not)\b", q, re.I)
        ):
            continue
        if len(set(row["choices"])) != 4 or a not in row["choices"]:
            continue
        pool.setdefault(normalize(q), (q, a, row["choices"]))
    return random.Random(199).sample(list(pool.values()), 48)


def parse(text, options):
    text = text.strip().casefold()
    m = re.fullmatch(r"\(?([a-d])\)?[.)]?", text)
    if m:
        return options[ord(m[1]) - 97], "letter"
    m = re.match(r"^\(?([a-d])[.)\:]\s+", text)
    value = text[m.end() :] if m else text
    hits = [opt for opt in options if opt.casefold().rstrip(".") == value.rstrip(".")]
    if len(hits) == 1 and (not m or hits[0] == options[ord(m[1]) - 97]):
        return hits[0], "option_text"
    return None, "unparsed"


def evaluate(ask, rows):
    rng = random.Random(199)
    out = {}

    def score(key, messages, ref):
        answer = ask(messages)
        stats = out.setdefault(key, Counter())
        stats["total"] += 1
        stats["exact"] += normalize(answer) == normalize(ref)
        stats["contains"] += f" {normalize(ref)} " in f" {normalize(answer)} "
        stats["f1_sum"] += metrics(answer, ref)[1]

    for q, a, _ in rows[:24]:
        score("factual", [q], a)
    for _ in range(16):
        boxes = rng.randint(3, 15)
        per = rng.randint(4, 18)
        lost = rng.randint(1, per)
        score(
            "reasoning",
            [
                f"A shop has {boxes} boxes with {per} pens each. It sells {lost} pens in total. How many pens remain? Give only the number."
            ],
            str(boxes * per - lost),
        )
    c = out["consistency"] = Counter()
    for q, a, opts in rows[24:36]:
        opts = list(opts)
        rng.shuffle(opts)
        picks = []
        semantic = []
        for order in (opts, opts[::-1]):
            prompt = (
                q
                + "\n"
                + "\n".join(f"{l}. {x}" for l, x in zip("ABCD", order))
                + "\nReply with the letter only."
            )
            text = ask([prompt])
            value, kind = parse(text, order)
            semantic.append(value)
            c[kind] += 1
            m = re.fullmatch(r"\s*\(?([A-D])\)?[.)]?\s*", text, re.I)
            picks.append(order[ord(m[1].upper()) - 65] if m else None)
        c["parsed_pairs"] += None not in semantic
        c["parsed_same"] += semantic[0] is not None and semantic[0] == semantic[1]
        c["parsed_both_correct"] += semantic == [a, a]
        c["total"] += 1
        c["valid_pair"] += None not in picks
        c["same_answer"] += picks[0] is not None and picks[0] == picks[1]
        c["both_correct"] += picks == [a, a]
    for i in range(10):
        a, b, c = rng.sample(
            ["amber", "green", "indigo", "blue", "orange", "silver", "purple", "red"], 3
        )
        score(
            "dialogue",
            [
                f"The north door is {a}. The south door is {b}.",
                "Understood.",
                f'The north door is now {c}. What color is the {"north" if i%2 else "south"} door? Answer with one color.',
            ],
            c if i % 2 else b,
        )
    return out


def run(data, model, phi):
    from llama_cpp import Llama

    file, digest = {
        "phi": (phi, PHI),
        "coder": (fetch11.MODEL, fetch11.SPEC["sha256"]),
    }[model]
    verify(file, digest)
    rows = facts(data)
    engine = Llama(
        model_path=str(file), n_threads=2, n_threads_batch=2, n_ctx=1024, verbose=False
    )
    clock = time.monotonic()
    lengths = Counter()

    def ask(contents):
        messages = [dict(role="system", content=PROFILE)] + [
            dict(role="user" if i % 2 == 0 else "assistant", content=text)
            for i, text in enumerate(contents)
        ]
        choice = engine.create_chat_completion(
            messages=messages, temperature=0, max_tokens=32
        )["choices"][0]
        lengths[choice["finish_reason"]] += 1
        return choice["message"]["content"].strip()

    try:
        report = evaluate(ask, rows)
    finally:
        engine.close()
    return dict(
        model=model,
        seconds=round(time.monotonic() - clock, 2),
        finish=lengths,
        scores=report,
    )


if __name__ == "__main__":
    print(
        json.dumps(
            run(
                Path(sys.argv[1]),
                sys.argv[2],
                Path(sys.argv[3]) if len(sys.argv) > 3 else None,
            ),
            indent=2,
        )
    )
