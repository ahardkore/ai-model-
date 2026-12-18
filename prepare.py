"""Prepare a deduplicated character-compatible train/validation split."""
import argparse
from collections import Counter
import json
from pathlib import Path
import random


def records(folder):
    for file in sorted(folder.rglob('*')):
        if not file.is_file() or file.suffix.lower() not in ('.txt','.md','.jsonl'):
            continue
        text = file.read_text(encoding='utf8')
        if file.suffix.lower() == '.jsonl':
            for row in text.splitlines():
                if row.strip():
                    item = json.loads(row)
                    yield f"User: {item['user'].strip()}\nPi: {item['assistant'].strip()}"
        else:
            yield from (part.strip() for part in text.split('\n\n') if part.strip())


def prepare(folder, output, percent=10):
    if not 0 < percent < 100:
        raise ValueError('Holdout percentage must be between 0 and 100')
    if folder.resolve() in output.resolve().parents:
        raise ValueError('Keep output outside the source directory')
    counts = Counter(records(folder))
    items = sorted(counts)
    random.Random(42).shuffle(items)
    remaining = Counter(c for item in items for c in set(item))
    train, valid = [], []
    target = max(1, round(len(items)*percent/100))
    for item in items:
        chars = set(item)
        if len(valid)<target and len(item)>1 and min(remaining[c] for c in chars)>1:
            valid.append(item)
            remaining.subtract(chars)
        else:
            train.append(item)
    if not valid or not train:
        raise ValueError('Need more distinct records with overlapping characters')
    output.mkdir(parents=True, exist_ok=False)
    for name, rows in [('train',train), ('validation',valid)]:
        (output/(name+'.txt')).write_text('\n\n'.join(rows)+'\n', encoding='utf8')
    return dict(training=len(train), validation=len(valid), duplicates=sum(counts.values())-len(items))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--percent', type=int, default=10)
    args = parser.parse_args()
    print(json.dumps(prepare(args.source,args.output,args.percent)))
