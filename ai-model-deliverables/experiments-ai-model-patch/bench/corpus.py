"""Build a char-level corpus from the repository's own ASCII Python sources."""
from pathlib import Path


def build(root, limit=600000):
    root = Path(root)
    texts = []
    files = sorted(root.glob('*.py'))
    for path in files:
        try:
            text = path.read_text(encoding='utf8')
        except UnicodeDecodeError:
            continue
        if not text.isascii():
            continue
        texts.append(text)
        if sum(map(len, texts)) >= limit:
            break
    joined = '\n'.join(texts)
    cut = int(len(joined)*.9)
    cut = joined.find('\n', cut) + 1
    return joined[:cut], joined[cut:]
