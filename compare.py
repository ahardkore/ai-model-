"""Score exported versions against the same UTF-8 reference, normalized by bytes."""
import argparse
import json
from pathlib import Path
import math
from language import encode
from tiny import Engine, evaluate


def compare(paths,text):
    results = []
    for path in paths:
        engine = Engine(path)
        ids = encode(text,engine.chars,engine.pairs)
        if len(ids)<2:
            raise ValueError('Reference needs at least two tokens per model')
        first = engine.chars[ids[0]]
        size = len(text.encode()) - (len(first) if engine.byte else len(first.encode()))
        loss = float(evaluate(engine.w,ids,engine.heads))
        results.append(dict(model=str(path), tokens=len(ids)-1, loss=loss,
                            bits_per_byte=loss*(len(ids)-1)/size/math.log(2)))
    return sorted(results,key=lambda row:row['bits_per_byte'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference',type=Path)
    parser.add_argument('models',type=Path,nargs='+')
    args = parser.parse_args()
    print(json.dumps(compare(args.models,args.reference.read_text(encoding='utf8')),indent=2))
