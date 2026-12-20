"""Fit graph vs excerpt scoring using only WebQuestions trainmodel and constructed positives."""

import json, sys
from pathlib import Path
from collections import Counter
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
import train_plan99, rank_scale99 as r, planner99, geo32, semantic41


def groups(folder, split):
    answers = {
        v["qId"]: {geo32.key(a) for a in v["answers"]}
        for v in train_plan99.read(folder, split)
    }
    with (folder / ("large-" + split)).open() as f:
        for line in f:
            ident, text, kind, raw = json.loads(line)
            options = [r.Candidate(*v) for v in raw]
            yield (text, kind, options), [
                int(geo32.key(c.value) in answers[ident]) for c in options
            ]


EXTRA = {
    "birth place": "where is entity from originally|what city was entity born in|birthplace of entity",
    "birth date": "on which date was entity born|entity birthday|when is the birthday of entity",
    "birth country": "what nation was entity born in|birth country of entity",
    "death date": "date entity died|when did entity pass away",
    "description": "who was entity|tell me about entity",
    "population": "number of inhabitants of entity|what is the population of entity|how many residents live in entity",
    "latitude": "latitude of entity",
    "longitude": "longitude of entity",
    "time zone": "time zone in entity|what timezone does entity use",
    "state": "what state is entity located in|which state contains entity",
    "country": "which nation contains entity|what country is entity located in",
    "capital": "capital of the birth country of entity|what is the capital of the country where entity was born",
    "currency": "what money do they use in entity|currency in entity",
    "currency code": "currency code in entity",
    "language": "what official language is used in entity",
}


def synthetic():
    for kind, fields in r.FIELDS.items():
        labels = fields + ["capital", "currency", "currency code", "language"]
        for goal in labels:
            for text in [r.PROMPTS[goal]] + EXTRA[goal].split("|"):
                options = [
                    r.Candidate(
                        (
                            str(i)
                            if k in ("latitude", "longitude", "population")
                            else "value " + chr(65 + i)
                        ),
                        k,
                        "",
                    )
                    for i, k in enumerate(labels)
                ]
                yield (text.lower(), kind, options), [int(k == goal) for k in labels]


def fit(folder):
    prompts = list(r.PROMPTS.values())
    m = dict(
        dense=semantic41.embed(prompts),
        lex=np.stack([planner99.lexical(t) for t in prompts]),
    )
    X = []
    Y = []
    weights = []
    stats = Counter()
    data = list(groups(folder, "trainmodel"))
    stats["real"] = len(data)
    data += list(synthetic())
    stats["synthetic"] = len(data) - stats["real"]
    texts = [hit[0] for hit, _ in data]
    vectors = np.vstack(
        [semantic41.embed(texts[i : i + 16]) for i in range(0, len(texts), 16)]
    )
    for (hit, labels), v in zip(data, vectors):
        for sims in (
            dict(zip(r.PROMPTS, m["dense"] @ v)),
            r.similarities(hit[0], m, False),
        ):
            X.extend(r.features(*hit, sims))
            Y.extend(labels)
            weights.extend([5 if not hit[2][0].proof else 1] * len(labels))
    x = np.stack(X)
    scaler = StandardScaler()
    z = scaler.fit_transform(x)
    # One targeted pass over hard training negatives only, never validation/test.
    model = LogisticRegression(C=0.2, max_iter=400).fit(z, Y, sample_weight=weights)
    hard = (model.decision_function(z) > -1) & (np.asarray(Y) == 0)
    stats["hard_negatives"] = int(hard.sum())
    model.fit(z, Y, sample_weight=np.asarray(weights) * (1 + 2 * hard))
    m["coef"] = model.coef_[0] / scaler.scale_
    m["bias"] = model.intercept_[0] - m["coef"] @ scaler.mean_
    np.testing.assert_allclose(
        x @ m["coef"] + m["bias"], model.decision_function(z), atol=1e-4
    )
    np.savez_compressed(r.MODEL, **m)
    stats["samples"] = len(Y)
    stats["positive"] = sum(Y)
    print(json.dumps(stats, indent=2))


def validate(folder):
    stats = Counter()
    rows = []
    for hit, labels in groups(folder, "val"):
        picked, score = r.choose(hit)
        correct = labels[hit[2].index(picked)]
        stats["groups"] += 1
        stats["oracle"] += max(labels)
        for cut in [-10, -3, -2, -1, 0, 1, 2, 3]:
            if score >= cut:
                stats[f"{cut}_total"] += 1
                stats[f"{cut}_correct"] += correct
        if score >= 0:
            rows.append((hit[0], picked.rel, round(score, 1), correct))
    print(json.dumps(stats, indent=2))
    print(rows[:35], file=sys.stderr)


if __name__ == "__main__":
    (fit if sys.argv[2] == "train" else validate)(Path(sys.argv[1]))
