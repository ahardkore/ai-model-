"""Same IDs, two implementations, all vocabulary logits."""

import time, json, sys
from pathlib import Path
import numpy as np
import numpy99, qwen09, truth99


def run(file, start, count):
    model = qwen09.load()
    ids = []
    native = []
    targets = []
    try:
        labels = [model.tokenize(c, add_bos=False)[0] for c in [b"A", b"B"]]
        for q, opts, y in truth99.sample(file, start, count):
            for order in (opts, opts[::-1]):
                tokens = model.tokenize(
                    qwen09.question_prompt(q, order).encode(),
                    add_bos=False,
                    special=True,
                )
                model.reset()
                model.eval(tokens)
                ids.append(tokens)
                targets.append(y if order == opts else 1 - y)
                native.append(
                    np.ctypeslib.as_array(
                        model._ctx.get_logits(), shape=(model.n_vocab(),)
                    ).copy()
                )
    finally:
        model.close()
    clock = time.monotonic()
    x = np.array(native)
    y = numpy99.forward(qwen09.QWEN, ids)
    assert x.shape == y.shape and np.isfinite(y).all()
    cos = (x * y).sum(1) / (np.linalg.norm(x, axis=1) * np.linalg.norm(y, axis=1))
    a = x[:, labels].argmax(1)
    b = y[:, labels].argmax(1)

    def positions(logits):
        pairs = logits[:, labels].reshape(-1, 2, 2)
        left = pairs[:, 0, :]
        right = pairs[:, 1, ::-1]
        gold = np.array(targets[::2])
        return dict(
            picked_A=int((pairs.argmax(-1) == 0).sum()),
            changed=int((left.argmax(1) != right.argmax(1)).sum()),
            forward=int((left.argmax(1) == gold).sum()),
            mirrored=int(((left + right).argmax(1) == gold).sum()),
        )

    return dict(
        llama_positions=positions(x),
        numpy_positions=positions(y),
        start=start,
        questions=count,
        prompts=len(ids),
        vocab=x.shape[1],
        numpy_seconds=round(time.monotonic() - clock, 2),
        cos_mean=float(cos.mean()),
        cos_min=float(cos.min()),
        top1=int((x.argmax(1) == y.argmax(1)).sum()),
        label_agreement=int((a == b).sum()),
        llama_correct=int((a == targets).sum()),
        numpy_correct=int((b == targets).sum()),
        mean_abs=float(np.abs(x - y).mean()),
    )


if __name__ == "__main__":
    print(
        json.dumps(run(Path(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])), indent=2)
    )
