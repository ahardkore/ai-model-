"""Independent centered differences against log-sum-exp, including repeated tokens."""

import numpy as np, json, tiny


def audit():
    rng = np.random.default_rng(1701)
    report = {}
    ids = np.array([1, 2, 1, 0])
    targets = np.array([2, 1, 0, 3])
    mask = np.array([1.0, 0.0, 1.0, 2.0])
    for mode in ["simple", "stack", "rope-gqa-swiglu"]:
        w = tiny.initialize("abcd", 4, 4, rng)
        if mode != "simple":
            u = tiny.initialize("abcd", 4, 4, rng)
            w.update({k + "1": u[k] for k in "QKVFG"})
        if mode.startswith("rope"):
            w["P"] = np.empty((4, 0))
            for suffix in ("", "1"):
                for k in "KV":
                    w[k + suffix] = w[k + suffix][:, :2].copy()
                w["U" + suffix] = rng.normal(0, 0.25, (4, 8))
        w = {k: v.astype(float) for k, v in w.items()}

        def objective():
            logits = tiny.forward(w, ids, heads=2)
            return float(
                np.average(
                    np.logaddexp.reduce(logits, axis=1)
                    - logits[np.arange(len(ids)), targets],
                    weights=mask,
                )
            )

        actual = mask.copy()
        loss, grad = tiny.forward(w, ids, targets, 2, actual)
        errors = []
        for k, value in w.items():
            for ix in np.ndindex(value.shape):
                x = value[ix]
                eps = 1e-5
                value[ix] = x + eps
                plus = objective()
                value[ix] = x - eps
                minus = objective()
                value[ix] = x
                errors.append(abs((plus - minus) / (2 * eps) - grad[k][ix]))
        report[mode] = dict(
            checked=len(errors),
            max_error=max(errors),
            mask_preserved=np.array_equal(actual, mask),
            loss_error=abs(loss - objective()),
        )
    w["O"] *= 1000
    report["extreme"] = dict(
        loss=float(tiny.forward(w, ids, targets, 2, mask.copy())[0]),
        reference=objective(),
    )
    return report


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2))
