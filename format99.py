"""Secondary grading diagnostic. Does not alter the strict suite scores."""

from pathlib import Path
from collections import Counter
import re, json, sys, random
import quality99 as suite


def run(data, phi):
    from llama_cpp import Llama

    suite.verify(phi, suite.PHI)
    rows = suite.facts(data)
    rng = random.Random(199)
    engine = Llama(
        model_path=str(phi), n_ctx=1024, n_threads=2, n_threads_batch=2, verbose=False
    )

    def ask(q):
        choice = engine.create_chat_completion(
            messages=[
                dict(role="system", content=suite.PROFILE),
                dict(role="user", content=q),
            ],
            temperature=0,
            max_tokens=32,
        )["choices"][0]
        return choice["message"]["content"]

    c = Counter()
    pairs = Counter()
    try:
        for _ in range(16):
            rng.randint(3, 15)
            per = rng.randint(4, 18)
            rng.randint(1, per)
        for q, a, opts in rows[24:36]:
            opts = list(opts)
            rng.shuffle(opts)
            picks = []
            for order in (opts, opts[::-1]):
                prompt = (
                    q
                    + "\n"
                    + "\n".join(f"{l}. {x}" for l, x in zip("ABCD", order))
                    + "\nReply with the letter only."
                )
                value, kind = suite.parse(ask(prompt), order)
                picks.append(value)
                c[kind] += 1
            pairs["total"] += 1
            pairs["valid"] += None not in picks
            pairs["same"] += None not in picks and picks[0] == picks[1]
            pairs["both_correct"] += picks == [a, a]
    finally:
        engine.close()
    return dict(formats=c, pairs=pairs)


if __name__ == "__main__":
    print(json.dumps(run(*map(Path, sys.argv[1:])), indent=2))
