"""UTF-8 BPE alphabet and reserved dialogue boundaries."""
import json

# Nonzero codepoints avoid NumPy fixed-width string NUL padding.
BYTE_VOCAB = [chr(256+i) for i in range(256)]
USER, ASSISTANT, END = '\x1d','\x1e','\x1f'
MARKERS = [USER,ASSISTANT,END]


def byte_mode(chars):
    return len(chars)>=256 and list(chars[:256])==BYTE_VOCAB


def chat_mode(chars):
    return byte_mode(chars) and list(chars[256:259])==MARKERS


def symbols(text, chat):
    return ''.join(chr(b) if chat and 29<=b<=31 else BYTE_VOCAB[b] for b in text.encode())


def decode(tokens, chars):
    text = ''.join(tokens)
    if not byte_mode(chars):
        return text
    return bytes(ord(c)-256 for c in text if ord(c)>=256).decode('utf8',errors='replace')


def format_records(text):
    parts=[]
    for line in text.split('\n'):
        if not line.strip():
            continue
        row=json.loads(line)
        messages=row.get('messages')
        if messages is None:
            messages=[{'role':'user','content':row['user']},{'role':'assistant','content':row['assistant']}]
        if not messages or len(messages)%2:
            raise ValueError('Expected complete user/assistant pairs')
        for i,msg in enumerate(messages):
            content=msg['content']
            if msg['role']!=('assistant' if i%2 else 'user') or not content.strip() or any(c in content for c in MARKERS):
                raise ValueError('Expected alternating nonempty user and assistant messages')
            parts.append((ASSISTANT if i%2 else USER)+content+(END if i%2 else ''))
    if not parts:
        raise ValueError('No dialogue records')
    return ''.join(parts)


def prompt(text, recent=(), policy=''):
    prefix = ''.join(USER+q+ASSISTANT+a+END for q,a in reversed(recent))
    return prefix+USER+(policy+'\n' if policy else '')+text+ASSISTANT


def response_mask(ids):
    import numpy as np
    active=False
    mask=[]
    for token in ids:
        mask.append(active and token not in (256,257))
        if token in (256,257,258):
            active=token==257
    return np.asarray(mask,dtype=bool)
