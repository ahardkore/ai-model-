"""Measure transfer without assuming that the closest record answers the question."""

from pathlib import Path
from collections import Counter
import sys, json
import lora99, compare_lora99, related99, packs08, qwen09
from benchmark09 import tally


def run(folder, adapter, start, count):
    data = compare_lora99.sample(folder, start, count)
    with packs08.connect(":memory:") as db:
        packs08.install(db, "nq")
        examples = [related99.lookup(db, q) for q, _ in data]
    records = {}
    result = dict(start=start, count=count)
    for mode in ["base", "retrieval", "prompt", "adapter_prompt"]:
        model = (
            None
            if mode == "retrieval"
            else lora99.load(adapter if mode == "adapter_prompt" else None)
        )
        values = []
        try:
            for (q, refs), example in zip(data, examples):
                if model:
                    model.reset()
                    messages = lora99.messages(q)
                    if mode != "base":
                        messages = related99.augment(messages, example)
                    pred = qwen09.complete(model, messages, 32)
                else:
                    pred = example[1] if example else ""
                values.append(compare_lora99.grade(pred, refs))
        finally:
            if model:
                model.close()
        records[mode] = values
        result[mode] = dict(
            exact=sum(x[0] for x in values),
            contains=sum(x[1] for x in values),
            f1=sum(x[2] for x in values) / count,
        )
    for old, new in [
        ("base", "prompt"),
        ("prompt", "adapter_prompt"),
        ("retrieval", "adapter_prompt"),
    ]:
        stats = result[old + "_to_" + new] = Counter()
        for a, b in zip(records[old], records[new]):
            tally(stats, a[0], b[0])
    return result


if __name__ == "__main__":
    print(
        json.dumps(
            run(
                Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
            ),
            indent=2,
        )
    )
