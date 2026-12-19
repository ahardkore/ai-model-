"""Compare both byte BPE encoders without touching validation during fitting."""

from pathlib import Path
import json, sys, time
import tokenizer09 as fast
import language


def run(root):
    train = (root / "train.txt").read_text()
    valid = (root / "valid.txt").read_text()
    report = {"bytes": len(valid.encode())}
    for name in ("legacy", "word_frequency"):
        start = time.perf_counter()
        if name == "legacy":
            v, p, _ = language.fit(train, 512, chat=True)
        else:
            v, p = fast.fit(train.splitlines(), 512)
        duration = time.perf_counter() - start
        encode = fast.Encoder(p)
        t = time.perf_counter()
        old = language.encode(valid, v, p)
        legacy = time.perf_counter() - t
        t = time.perf_counter()
        new = encode(valid)
        optimized = time.perf_counter() - t
        if old != new:
            raise ValueError("Merge ranks disagree")
        report[name] = dict(
            vocab=len(v),
            tokens=len(new),
            fit_ms=1000 * duration,
            original_encode_ms=legacy * 1000,
            heap_encode_ms=optimized * 1000,
        )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    run(Path(sys.argv[1]))
