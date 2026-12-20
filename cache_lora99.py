from pathlib import Path
import numpy as np
import json, sys
import numpy99, qwen09, lora99


def run(folder, dest, count):
    model = qwen09.load()
    samples = []
    try:
        for q, refs in lora99.cases(folder, True):
            tokens, target = lora99.encode(model, q, refs[0])
            if len(target) <= 12:
                samples.append((tokens, target))
            if len(samples) == count:
                break
    finally:
        model.close()
    if len(samples) != count:
        raise ValueError("Insufficient data")

    def tap(h, x, bounds):
        idx = np.concatenate(
            [
                np.arange(end - len(target), end)
                for end, (_, target) in zip(bounds[1:], samples)
            ]
        )
        return h[idx], x[idx]

    h, x = numpy99.forward(qwen09.QWEN, [t for t, _ in samples], tap=tap)
    y = np.concatenate([target for _, target in samples])
    np.savez(dest, h=h, x=x, y=y, lengths=[len(target) for _, target in samples])
    return dict(
        samples=count,
        tokens=len(y),
        hidden_rms=float(np.sqrt((h * h).mean())),
        residual_rms=float(np.sqrt((x * x).mean())),
    )


if __name__ == "__main__":
    print(
        json.dumps(
            run(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])), indent=2
        )
    )
