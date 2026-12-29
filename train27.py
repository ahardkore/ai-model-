import hashlib, json, sys, subprocess
from collections import Counter
from pathlib import Path
import numpy as np, torch
import intent27 as model
from benchmark09 import tally
from pi_ai import features
from choice09 import words

URL = "https://api.github.com/repos/clinc/oos-eval/contents/data/data_full.json?ref=828f8093932c8fe6ca7936c3d2e52903b1c523de"
SHA = "36923c3705a59e08fe9c3883d8bc2dd966ef93e22cb78ac41171782a698d56e0"


def fit(rows, valid):
    torch.manual_seed(27)
    torch.set_num_threads(2)
    labels = sorted({y for _, y in rows})
    data = [model.features(q) for q, _ in rows + valid]
    counts = Counter(k for _, keys in data[: len(rows)] for k in keys)
    keys = sorted(k for k, n in counts.items() if n >= 2)
    vocab = {k: i for i, k in enumerate(keys)}
    x = torch.tensor(np.stack([v for v, _ in data]))
    ids = [[vocab[k] for k in terms if k in vocab] for _, terms in data]
    width = max(map(len, ids))
    idx = torch.tensor([a + [len(keys)] * (width - len(a)) for a in ids])
    norm = torch.tensor([max(1, len(a)) ** 0.5 for a in ids])[:, None]
    y = torch.tensor([labels.index(t) for _, t in rows + valid])
    n = len(rows)
    dense = torch.nn.Linear(x.shape[1], len(labels))
    sparse = torch.nn.EmbeddingBag(
        len(keys) + 1, len(labels), mode="sum", padding_idx=len(keys)
    )
    torch.nn.init.zeros_(sparse.weight)
    opt = torch.optim.AdamW(
        [*dense.parameters(), *sparse.parameters()], lr=0.05, weight_decay=0.01
    )
    history = []
    best = -1

    def logits(i):
        return dense(x[i]) + sparse(idx[i]) / norm[i]

    for epoch in range(16):
        for i in torch.randperm(n).split(256):
            loss = torch.nn.functional.cross_entropy(logits(i), y[i])
            opt.zero_grad()
            loss.backward()
            opt.step()
        with torch.no_grad():
            score = int((logits(slice(n, None)).argmax(1) == y[n:]).sum())
            history.append(score)
            if score > best:
                best = score
                np.savez_compressed(
                    model.MODEL,
                    labels=labels,
                    keys=keys,
                    dense=dense.weight.numpy().T,
                    bias=dense.bias.numpy(),
                    sparse=sparse.weight[:-1].numpy(),
                )
    model.load.cache_clear()
    return history


def compare(rows, test):
    # Inverted index for the historical unigram/bigram cosine baseline.
    from collections import defaultdict

    index = defaultdict(list)
    labels = []
    for q, y in rows:
        v = features(q)
        norm = sum(a * a for a in v.values()) ** 0.5 or 1
        for k, a in v.items():
            index[k].append((len(labels), a / norm))
        labels.append(y)
    results = {}
    for utility in (False, True):
        report = Counter()
        allowed = np.array([not utility or y in model.UTILITY for y in labels])
        results["utilities" if utility else "all"] = report
        for q, y in test:
            if utility and y not in model.UTILITY:
                continue
            scores = np.zeros(len(rows))
            for k, a in features(q).items():
                for j, b in index[k]:
                    scores[j] += a * b
            scores[~allowed] = -1
            old = labels[scores.argmax()] if scores.max() > 0 else "unknown"
            new = model.predict(q, utility)
            report["attempts"] += 1
            tally(report, old == y, new == y)
    return results


def run(path):
    if not path.exists():
        subprocess.run(
            [
                "curl",
                "-fsSL",
                "-H",
                "Accept: application/vnd.github.raw+json",
                URL,
                "-o",
                str(path),
            ],
            check=True,
        timeout=900,
        )
    if hashlib.sha256(path.read_bytes()).hexdigest() != SHA:
        raise ValueError("Dataset mismatch")
    d = json.loads(path.read_bytes())
    rows = d["train"]
    valid = d["val"]
    history = fit(rows, valid)
    seen = {tuple(words(q)) for q, _ in rows + valid}
    test = []
    for q, y in d["test"]:
        key = tuple(words(q))
        if key not in seen:
            test.append((q, y))
            seen.add(key)
    return dict(
        training=len(rows),
        validation=len(valid),
        history=history,
        excluded=len(d["test"]) - len(test),
        scores=compare(rows, test),
        sha256=hashlib.sha256(model.MODEL.read_bytes()).hexdigest(),
    )


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2))
