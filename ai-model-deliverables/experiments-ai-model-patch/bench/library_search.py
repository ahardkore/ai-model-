"""Search the public-domain library and return the matching passages with their sources.

A small language model cannot reliably recall exact procedures, so answers come from the
books themselves: each result is a passage copied from a named source, never a paraphrase.

    python bench/library_search.py "how do I build a gravity fed water pump"
    python bench/library_search.py "splint a broken arm" --subject medical --k 3
    python bench/library_search.py "Ecclesiastes time to every purpose" --subject theology

Library: the shards built by ``corpus_public.py`` (train and held-out, both indexed because
the library is for reading, not for scoring). Ranking is BM25 over lower-cased words.
"""
import argparse
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_LIBRARY = HERE.parent / 'data' / 'public-corpus'
WORD = re.compile(r"[a-z0-9]+")
STOP = frozenset("""a an and are as at be but by for from has have he her his i if in into is it its
me my not of on or our she so that the their them then there these they this to up us was we were
what when where which who will with would you your how do does did can could should about just than
too very also one all any been being more most over under out only own same some such no nor
""".split())
MAX_PASSAGE = 900


def tokens(text):
    return [w for w in WORD.findall(text.lower()) if w not in STOP and len(w) > 1]


def passages(text, max_chars=MAX_PASSAGE):
    """Blank-line paragraphs; long runs (for example KJV verses, one per line) are cut at
    line boundaries into pieces of at most ``max_chars``."""
    for para in re.split(r'\n\s*\n', text):
        para = ' '.join(para.split())
        if not para:
            continue
        if len(para) <= max_chars:
            yield para
            continue
        piece = ''
        for line in para.split(' '):
            if len(piece) + len(line) + 1 > max_chars and piece:
                yield piece
                piece = ''
            piece = f'{piece} {line}'.strip()
        if piece:
            yield piece


class Library:
    def __init__(self, passages_list, metas):
        self.texts = passages_list
        self.meta = metas
        self.postings = defaultdict(list)     # term -> [(doc, tf)]
        self.length = []
        for doc, text in enumerate(passages_list):
            words = tokens(text)
            self.length.append(len(words))
            for term, tf in Counter(words).items():
                self.postings[term].append((doc, tf))
        self.avg = sum(self.length) / max(1, len(self.length))

    @classmethod
    def from_directory(cls, root):
        root = Path(root)
        sources = json.loads((root / 'manifest.json').read_text(encoding='utf8'))['sources']
        user = root / 'user_manifest.json'
        if user.exists():
            sources = sources + json.loads(user.read_text(encoding='utf8'))['sources']
        texts, metas = [], []
        for entry in sources:
            body = (root / entry['shard']).read_text(encoding='utf8')
            for piece in passages(body):
                texts.append(piece)
                metas.append(dict(id=entry['id'], title=entry['title'], subject=entry['subject'], license=entry['license']))
        return cls(texts, metas)

    def search(self, query, k=3, subject=None, k1=1.2, b=0.75):
        terms = set(tokens(query))
        if not terms:
            return []
        scores = defaultdict(float)
        n = len(self.texts)
        for term in terms:
            posting = self.postings.get(term)
            if not posting:
                continue
            idf = math.log(1 + (n - len(posting) + .5) / (len(posting) + .5))
            for doc, tf in posting:
                if subject and self.meta[doc]['subject'] != subject:
                    continue
                norm = k1 * (1 - b + b * self.length[doc] / self.avg)
                scores[doc] += idf * tf * (k1 + 1) / (tf + norm)
        ranked = sorted(scores.items(), key=lambda item: -item[1])[:k]
        return [dict(score=round(score, 3), text=self.texts[doc], **self.meta[doc]) for doc, score in ranked]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('query')
    parser.add_argument('--library', type=Path, default=DEFAULT_LIBRARY)
    parser.add_argument('--k', type=int, default=3)
    parser.add_argument('--subject', choices=['literature', 'history', 'military', 'medical', 'survival',
                                              'homesteading', 'theology', 'encyclopedia'])
    args = parser.parse_args()
    library = Library.from_directory(args.library)
    hits = library.search(args.query, k=args.k, subject=args.subject)
    if not hits:
        print('No passage matched. Try different or fewer words.')
        return 1
    for hit in hits:
        print(f"[{hit['title']}] ({hit['subject']}, score {hit['score']})")
        print(hit['text'])
        print()
    return 0


if __name__ == '__main__':
    sys.exit(main())
