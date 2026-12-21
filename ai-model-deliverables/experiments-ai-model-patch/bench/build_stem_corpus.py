"""Training text for advanced mathematics, English grammar, physics, engineering and chemistry.

Sources are public-domain (GITenberg, Project Gutenberg) or CC BY 4.0 (OpenStax, already in the offline library).
Each source is cleaned with fetch_books.clean(), then split into 3000-character line-aligned blocks. A block is
held out for validation when sha256("<id>:<index>") % 10 == 0, the same rule as corpus_public.py.

No content screen: every block is kept, including the chemistry and the books flagged in the library (owner decision).
Keep counts are recorded in the manifest.

    python bench/build_stem_corpus.py --out data/stem-corpus
Output (gitignored data/): train/<subject>.txt, val/<subject>.txt, manifest.json, raw/<id>.txt
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_books as fb

ROOT = Path(__file__).resolve().parent.parent
LIBRARY = ROOT / 'data' / 'public-corpus' / 'books'
BLOCK_CHARS = 3000

SOURCES = [
    # (id, subject, GITenberg repository, title)
# Chemistry: Gutenberg chemistry texts and OpenStax Chemistry 2e (CC BY-NC-SA). No content screen: owner decision.
    ('english-grammar-1', 'english-grammar', 'An-English-Grammar_14006', 'An English Grammar'),
    ('english-grammar-2', 'english-grammar', 'A-Grammar-of-the-English-Tongue_15097', 'A Grammar of the English Tongue'),
    ('english-grammar-3', 'english-grammar', 'English-Grammar-in-Familiar-Lectures--13-Accompanied-by-a-compendium-embracing-a-new-systemat__14070', 'English Grammar in Familiar Lectures'),
    ('calculus-made-easy', 'advanced-mathematics', 'Calculus-Made-Easy--13-Being-a-very-simplest-introduction-to-those-beautiful-methods-which-ar__33283', 'Calculus Made Easy'),
    ('euclid-elements', 'advanced-mathematics', 'The-First-Six-Books-of-the-Elements-of-Euclid_21076', 'The First Six Books of the Elements of Euclid'),
    ('plane-trigonometry', 'advanced-mathematics', 'Elements-of-Plane-Trigonometry--13-For-the-use-of-the-junior-class-of-mathematics-in-the-Univ__32973', 'Elements of Plane Trigonometry'),
    ('theory-of-equations', 'advanced-mathematics', 'First-Course-in-the-Theory-of-Equations_29785', 'First Course in the Theory of Equations'),
    ('steam-engines-reference', 'engineering', 'Steam-EnginesMachinery-s-Reference-Series-Number-70_34701', "Steam Engines (Machinery's Reference Series)"),
    ('steam-engine-explained', 'engineering', 'The-Steam-Engine-Familiarly-Explained-and-Illustrated-With-an-historical-sketch-of-its-invent__55428', 'The Steam Engine Familiarly Explained and Illustrated'),
    ('steam-engine-growth', 'engineering', 'A-History-of-the-Growth-of-the-Steam-Engine_35916', 'A History of the Growth of the Steam Engine'),
    ('chemistry-elements-1', 'chemistry', 'Elements-of-Chemistry-In-a-New-Systematic-Order-Containing-all-the-Modern-Discoveries_30775', 'Elements of Chemistry in a New Systematic Order'),
    ('chemistry-agricultural', 'chemistry', 'Elements-of-Agricultural-Chemistry_24931', 'Elements of Agricultural Chemistry'),
]
# Already in the offline library (OpenStax CC BY 4.0 and Gutenberg), so read from there
LIBRARY_SOURCES = [
    ('openstax-physics', 'physics', 'physics.txt', 'University Physics (OpenStax)'),
    ('openstax-statistics', 'advanced-mathematics', 'statistics.txt', 'Introductory Statistics (OpenStax)'),
    ('relativity', 'physics', 'relativity-the-special-and-general-theory.txt', 'Relativity: The Special and General Theory'),
    # OpenStax, CC BY-NC-SA 4.0 (owner decision: non-commercial use allowed)
    ('openstax-calculus-1', 'advanced-mathematics', 'calculus-volume-1.txt', 'Calculus Volume 1 (OpenStax)'),
    ('openstax-calculus-2', 'advanced-mathematics', 'calculus-volume-2.txt', 'Calculus Volume 2 (OpenStax)'),
    ('openstax-calculus-3', 'advanced-mathematics', 'calculus-volume-3.txt', 'Calculus Volume 3 (OpenStax)'),
    ('openstax-university-physics-1', 'physics', 'university-physics-volume-1.txt', 'University Physics Volume 1 (OpenStax)'),
    ('openstax-university-physics-2', 'physics', 'university-physics-volume-2.txt', 'University Physics Volume 2 (OpenStax)'),
    ('openstax-university-physics-3', 'physics', 'university-physics-volume-3.txt', 'University Physics Volume 3 (OpenStax)'),
    ('openstax-additive-manufacturing', 'engineering', 'additive-manufacturing-essentials.txt', 'Additive Manufacturing Essentials (OpenStax)'),
    ('openstax-writing-guide', 'english-grammar', 'writing-guide.txt', 'Writing Guide with Handbook (OpenStax)'),
    ('openstax-chemistry-2e', 'chemistry', 'chemistry-2e.txt', 'Chemistry 2e (OpenStax)'),
    # Chemistry: Atoms First 2e is in the library but not in training: about 8% of its text is shared with Chemistry 2e,
    # which would leak into the held-out split.
]

def blocks(text):
    """About BLOCK_CHARS per block, cut on line boundaries."""
    out, current = [], []
    size = 0
    for line in text.split('\n'):
        current.append(line)
        size += len(line) + 1
        if size >= BLOCK_CHARS:
            out.append('\n'.join(current))
            current, size = [], 0
    if current:
        out.append('\n'.join(current))
    return out


def split_of(key, index):
    digest = hashlib.sha256(f'{key}:{index}'.encode('utf8')).digest()
    return 'val' if int.from_bytes(digest[:4], 'big') % 10 == 0 else 'train'


def html_to_text(markup):
    from html.parser import HTMLParser

    class Text(HTMLParser):
        BLOCK = {'p', 'div', 'br', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'li', 'tr', 'blockquote', 'pre'}

        def __init__(self):
            super().__init__()
            self.parts, self.skip = [], 0

        def handle_starttag(self, tag, attrs):
            if tag in ('script', 'style'):
                self.skip += 1
            elif tag in self.BLOCK:
                self.parts.append('\n')

        def handle_endtag(self, tag):
            if tag in ('script', 'style'):
                self.skip = max(0, self.skip - 1)
            elif tag in self.BLOCK:
                self.parts.append('\n')

        def handle_data(self, data):
            if not self.skip:
                self.parts.append(data)

    parser = Text()
    parser.feed(markup)
    return re.sub(r'\n{3,}', '\n\n', ''.join(parser.parts))


def latex_to_text(source):
    """Plain reading text from a LaTeX source: the document body, comments and commands removed, math kept."""
    body = source.replace('\r\n', '\n').replace('\r', '\n')
    if '\\begin{document}' in body:
        body = body.split('\\begin{document}', 1)[1]
    body = body.split('\\end{document}')[0]
    body = re.sub(r'(?<!\\)%.*', '', body)
    body = re.sub(r'\\begin\{[^}]*\}(\[[^\]]*\])?|\\end\{[^}]*\}', '\n', body)
    body = re.sub(r'\\(?:section|subsection|chapter|paragraph)\*?\{([^}]*)\}', r'\n\n## \1\n', body)
    body = re.sub(r'\\(?:emph|textit|textbf|textrm|text|mbox|hbox|underline|sc|small)\{([^}]*)\}', r'\1', body)
    body = re.sub(r'\\(?:label|index|cite|ref|pageref|includegraphics|footnote)(?:\[[^\]]*\])?\{[^}]*\}', '', body)
    body = re.sub(r'\\[a-zA-Z]+\*?(?:\[[^\]]*\])?', '', body)
    body = re.sub(r'(?m)^\s*\d{1,4}\.?\s*(?:png|jpg)?[ivxlc]*\s*$', '', body)
    body = body.replace('{', '').replace('}', '').replace('~', ' ').replace('\\\\', '\n')
    return re.sub(r'\n{3,}', '\n\n', body).strip() + '\n'


def repo_text(repo):
    """The text of one GITenberg edition: a plain .txt file if there is one, otherwise HTML or LaTeX converted."""
    tree = json.loads(fb.gh(f'repos/GITenberg/{repo}/git/trees/master', '-X', 'GET', '-f', 'recursive=1'))
    blobs = [item for item in tree.get('tree', []) if item['type'] == 'blob']
    plain = [b for b in blobs if b['path'].lower().endswith('.txt') and not re.search(r'readme|licen|images?/|old/', b['path'].lower())]
    if plain:
        parts, _ = fb.text_parts(repo, 'master')
        return b'\n\n'.join(fb.gh(f'repos/GITenberg/{repo}/git/blobs/{p["sha"]}', '-X', 'GET', raw=True) for p in parts), 'txt'
    for suffix, kind in (('.htm', 'html'), ('.html', 'html'), ('.tex', 'tex')):
        found = [b for b in blobs if b['path'].lower().endswith(suffix) and 'images' not in b['path'].lower()]
        if found:
            best = max(found, key=lambda b: b.get('size', 0))
            raw = fb.gh(f'repos/GITenberg/{repo}/git/blobs/{best["sha"]}', '-X', 'GET', raw=True).decode('utf8', 'replace')
            return (html_to_text(raw) if kind == 'html' else latex_to_text(raw)).encode('utf8'), kind
    raise ValueError(f'no text in {repo}')


def load_repo(repo, title, raw_dir):
    cache = raw_dir / f'{repo}.txt'
    if cache.exists():
        return cache.read_text(encoding='utf8')
    raw, kind = repo_text(repo)
    text = fb.clean(raw, title) if kind == 'txt' else raw.decode('utf8').replace('\r\n', '\n')
    if not fb.english(text):
        raise ValueError(f'{repo} is not English')
    cache.write_text(text, encoding='utf8')
    return text


def build(out):
    raw_dir = out / 'raw'
    raw_dir.mkdir(parents=True, exist_ok=True)
    (out / 'train').mkdir(exist_ok=True)
    (out / 'val').mkdir(exist_ok=True)
    sources = []
    texts = []
    for source_id, subject, repo, title in SOURCES:
        try:
            texts.append((source_id, subject, title, load_repo(repo, title, raw_dir), repo))
        except Exception as error:
            print('skip', source_id, str(error)[:160])
    for source_id, subject, filename, title in LIBRARY_SOURCES:
        texts.append((source_id, subject, title, (LIBRARY / filename).read_text(encoding='utf8'), filename))

    pieces = {}
    for source_id, subject, title, text, origin in texts:
        kept = dropped = 0
        # No content screen: every block is kept (owner decision).
        for index, block in enumerate(blocks(text)):
            split = split_of(source_id, index)
            pieces.setdefault((subject, split), []).append(block)
            kept += 1
        sources.append(dict(id=source_id, subject=subject, title=title, origin=origin, characters=len(text),
                            blocks_kept=kept, blocks_dropped=dropped))
        print(f'{source_id:24} {subject:22} kept {kept:5} dropped {dropped:3}  {title}')

    for (subject, split), chunks in pieces.items():
        (out / split / f'{subject}.txt').write_text('\n\n'.join(chunks) + '\n', encoding='utf8')
    totals = {}
    for split in ('train', 'val'):
        totals[split] = sum(len(c) for (s, sp), chunks in pieces.items() if sp == split for c in chunks)
    manifest = dict(split_rule=f'{BLOCK_CHARS}-char line-aligned blocks; block i is held out when '
                               'sha256("<id>:<i>") % 10 == 0; no blocks are dropped',
                    sources=sources, characters=totals)
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=1, ensure_ascii=False), encoding='utf8')
    print('characters', totals)
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', type=Path, default=ROOT / 'data' / 'stem-corpus')
    args = parser.parse_args()
    build(args.out)
