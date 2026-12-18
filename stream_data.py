"""Streaming JSONL batches with bounded shuffling and response-only labels."""
import random
import numpy as np
from dialogue import format_records, response_mask
from language import encode


def records(path):
    paths=sorted(path.rglob('*.jsonl')) if path.is_dir() else [path]
    for source in paths:
        with source.open(encoding='utf8') as stream:
            for line_no,line in enumerate(stream,1):
                if line.strip():
                    try:
                        yield format_records(line)
                    except (KeyError,TypeError,ValueError,AttributeError) as exc:
                        raise ValueError(f'{source}:{line_no}: invalid dialogue') from exc


def windows(path, vocab, pairs, context):
    # A long conversation is split into overlapping contexts; score each target once.
    for text in records(path):
        ids=np.asarray(encode(text,vocab,pairs),dtype=np.int64)
        labels=np.where(response_mask(ids),ids,-100)
        offset=1
        while offset<len(ids):
            end=min(len(ids),context+1 if offset==1 else offset+max(1,context//2))
            start=max(0,end-1-context)
            y=labels[start+1:end].copy()
            y[:offset-start-1]=-100
            if np.any(y!=-100):
                yield ids[start:end-1],y
            offset=end


def shuffled(source, capacity, rng):
    buffer=[]
    for item in source:
        if len(buffer)<capacity:
            buffer.append(item)
        else:
            idx=rng.randrange(capacity)
            yield buffer[idx]
            buffer[idx]=item
    rng.shuffle(buffer)
    yield from buffer


def batches(path, vocab, pairs, context, batch, seed=None, buffer=256):
    source=windows(path,vocab,pairs,context)
    if seed is not None:
        source=shuffled(source,buffer,random.Random(seed))
    pending=[]
    for item in source:
        pending.append(item)
        if len(pending)==batch:
            yield pad(pending)
            pending=[]
    if pending:
        yield pad(pending)


def pad(rows):
    width=max(len(x) for x,y in rows)
    x=np.zeros((len(rows),width),dtype=np.int64)
    y=np.full_like(x,-100)
    for i,(tokens,labels) in enumerate(rows):
        x[i,:len(tokens)]=tokens
        y[i,:len(labels)]=labels
    return x,y


def bucket_batches(rows,batch,seed):
    """Opt-in in-memory path: minimize right padding without a fixed batch order."""
    ordered=list(rows)
    rng=random.Random(seed)
    rng.shuffle(ordered)
    ordered.sort(key=lambda row:len(row[0]))
    starts=list(range(0,len(ordered),batch))
    rng.shuffle(starts)
    for start in starts:
        yield pad(ordered[start:start+batch])
