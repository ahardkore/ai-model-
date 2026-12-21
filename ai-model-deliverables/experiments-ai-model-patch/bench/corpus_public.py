"""Public-domain text corpus: Shakespeare (Tiny Shakespeare and the Complete Works), KJV Bible,
and Project Gutenberg books from the GITenberg mirror, grouped by subject.

Each source is downloaded once into ``<out>/raw`` (cached), converted to UTF-8 text with the
Project Gutenberg licence header and footer removed, and written as one shard. The split is
decided per source by ``sha256(source id) % 10 == 0`` -> validation, the same rule as
``corpus_large.py``, so growing the list never moves an existing source between splits.

Sources are pinned to GitHub archive URLs and recorded with SHA-256 in ``corpus_public_manifest.json``.
``--verify`` checks the cache and shards against the manifest.

Excluded on purpose (not in this list): firearm, explosive, poison and drug-synthesis manuals;
home-distillation instructions; and military manuals that contain demolition or bombing instructions
(the 1917 Manual of Military Training was dropped for this reason). Military sources here are
history or classical strategy only.

    python bench/corpus_public.py --out data/public-corpus
    python bench/corpus_public.py --out data/public-corpus --verify
"""
import argparse
import hashlib
import io
import json
import re
import sys
import tarfile
import unicodedata
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

HERE = Path(__file__).resolve().parent
GITENBERG = 'https://codeload.github.com/GITenberg/{repo}/tar.gz/refs/heads/master'

# id, subject, title, source, member (file inside the archive, or None for html), license
SOURCES = [
    dict(id='tinyshakespeare', subject='literature', title='Tiny Shakespeare (char-rnn)',
         url='https://codeload.github.com/karpathy/char-rnn/tar.gz/refs/heads/master',
         member='char-rnn-master/data/tinyshakespeare/input.txt', license='public domain (Shakespeare)'),
    dict(id='kjv', subject='theology', title='King James Bible (verse per line)',
         url='https://codeload.github.com/thiagobodruk/bible/tar.gz/refs/heads/master',
         member='bible-master/json/en_kjv.json', license='public domain (KJV); archive MIT'),
    dict(id='shakespeare-complete', subject='literature', title='The Complete Works of William Shakespeare',
         repo='The-Complete-Works-of-William-Shakespeare_100', member='100-0.txt', license='Project Gutenberg'),
    dict(id='gibbon-decline-2', subject='history', title='Decline and Fall of the Roman Empire, vol. 2',
         repo='History-of-the-Decline-and-Fall-of-the-Roman-Empire---Volume-2_732', member='732.txt', license='Project Gutenberg'),
    dict(id='plutarch-lives-1', subject='history', title="Plutarch's Lives, vol. 1",
         repo='Plutarch-s-Lives-Volume-I_14033', member='14033.txt', license='Project Gutenberg'),
    dict(id='woodcraft', subject='survival', title='Woodcraft and Camping (Nessmuk)',
         repo='Woodcraft-and-Camping_34607', member='34607-8.txt', license='Project Gutenberg'),
    dict(id='boy-scouts-1911', subject='survival', title='The Boy Scouts Handbook, 1911 first edition',
         repo='Boy-Scouts-HandbookThe-First-Edition-1911_29558', member='29558-h/29558-h.htm', html=True, license='Project Gutenberg'),
    dict(id='sun-tzu', subject='military', title='Sun Tzu on the Art of War (Giles translation)',
         repo='Sun-Tzu-on-the-Art-of-War-The-Oldest-Military-Treatise-in-the-World_66706', member='66706-0.txt', license='Project Gutenberg'),
    dict(id='cobb-anatomy', subject='medical', title="Cobb's Anatomy (1900)",
         repo='Cobb-s-Anatomy_1222', member='1222.txt', license='Project Gutenberg'),
    dict(id='augustine-confessions', subject='theology', title='The Confessions of St. Augustine',
         repo='The-Confessions-of-St.-Augustine_3296', member='3296.txt', license='Project Gutenberg'),
    dict(id='roman-farm-cato-varro', subject='homesteading', title='Roman Farm Management: Cato and Varro',
         repo='Roman-Farm-ManagementThe-Treatises-of-Cato-and-Varro_12140', member='12140.txt', license='Project Gutenberg'),
    dict(id='rural-hygiene', subject='homesteading', title='Rural Hygiene',
         repo='Rural-Hygiene_29555', member='29555.txt', license='Project Gutenberg'),
    dict(id='physiology-hygiene', subject='medical', title='A Treatise on Physiology and Hygiene',
         repo='A-Treatise-on-Physiology-and-HygieneFor-Educational-Institutions-and-General-Readers_34211', member='34211.txt', license='Project Gutenberg'),
    dict(id='britannica-11-vol9-slice5', subject='encyclopedia', title='Encyclopaedia Britannica 11th ed., vol. 9 slice 5 (English history)',
         repo='Encyclopaedia-Britannica-11th-Edition-Volume-9-Slice-5English-History_35236', member='35236.txt', license='Project Gutenberg'),
    dict(id='water-supply-world', subject='homesteading', title='The History of the Water Supply of the World',
         repo='History-of-the-Water-Supply-of-the-World-arranged-in-a-comprehensive-form-from-eminent-author__66130', license='Project Gutenberg'),
    dict(id='water-purification-1911', subject='homesteading', title='Water Purification (American Society of Civil Engineers, 1911)',
         repo='Transactions-of-the-American-Society-of-Civil-Engineers-vol.-LXXII-June-1911Water-Purificatio__27632', license='Project Gutenberg'),
    dict(id='vegetable-gardening-abc', subject='homesteading', title='ABC of Vegetable Gardening',
         repo='ABC-of-Vegetable-Gardening_46052', license='Project Gutenberg'),
    dict(id='poultry-for-profit', subject='homesteading', title='Poultry for Profit',
         repo='Poultry-for-profit_75419', license='Project Gutenberg'),
    dict(id='poultry-house', subject='homesteading', title='Making a Poultry House',
         repo='Making-a-Poultry-House_44472', license='Project Gutenberg'),
    dict(id='fireplaces-chimneys-1889', subject='homesteading', title='Fireplaces and Chimneys (Farmers Bulletin, 1889)',
         repo='Fireplaces-and-Chimneys-Farmers-Bulletin-1889_48378', license='Project Gutenberg'),
    dict(id='farmhouse-plans-usda', subject='homesteading', title='USDA Farmers Bulletin 1738: Farmhouse Plans',
         repo='USDA-Farmers-Bulletin-No-1738-Farmhouse-Plans_59599', license='Project Gutenberg'),
    dict(id='knots-splices-ropework', subject='homesteading', title='Knots, Splices and Rope Work',
         repo='Knots-Splices-and-Rope-Work--13-A-Practical-Treatise-Giving-Complete-and-Simple-Directions-fo__13510', license='Project Gutenberg'),
    dict(id='canning-drying-1920s', subject='homesteading', title='Woman\'s Institute Library of Cookery: Canning and Drying',
         repo='Woman-s-Institute-Library-of-Cookery--13-Volume-5--Fruit-and-Fruit-Desserts--Canning-and-Dryin__9939', license='Project Gutenberg'),
    dict(id='curing-preserving-meats-game-fish', subject='homesteading', title='The Art and Mystery of Curing, Preserving and Potting Meats, Game and Fish',
         repo='The-art-and-mystery-of-curing-preserving-and-potting-all-kinds-of-meats-game-and-fish_71687', license='Project Gutenberg'),
    dict(id='meat-curing-sausage', subject='homesteading', title='Secrets of Meat Curing and Sausage Making',
         repo='Secrets-of-meat-curing-and-sausage-making-how-to-cure-hams-shoulders-bacon-corned-beef-etc-an__58495', license='Project Gutenberg'),
    dict(id='history-of-sanitation', subject='medical', title='History of Sanitation',
         repo='History-of-Sanitation_48329', license='Project Gutenberg'),
    dict(id='health-on-the-farm', subject='medical', title='Health on the Farm: A Manual of Rural Sanitation and Hygiene',
         repo='Health-on-the-Farm--A-Manual-of-Rural-Sanitation-and-Hygiene_26718', license='Project Gutenberg'),
    dict(id='carpentry-general', subject='homesteading', title='Carpentry',
         repo='Carpentry_70226', license='Project Gutenberg'),
    dict(id='rustic-carpentry', subject='homesteading', title='Rustic Carpentry',
         repo='Rustic-Carpentry_41668', license='Project Gutenberg'),
    dict(id='kings-mountain-rifles-history', subject='history', title='Rifles and Riflemen at the Battle of Kings Mountain (history)',
         repo='Rifles-and-Riflemen-at-the-Battle-of-Kings-Mountain-History-No-12_57246', license='Project Gutenberg'),
]

START = re.compile(r'\*\*\*\s*START OF (THE|THIS) PROJECT GUTENBERG', re.I)
END = re.compile(r'\*\*\*\s*END OF (THE|THIS) PROJECT GUTENBERG|^\s*End of (the )?Project Gutenberg|^\s*This Project Gutenberg eBook was originally marked', re.I | re.M)


class _Text(HTMLParser):
    BLOCK = {'p', 'div', 'br', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'li', 'tr', 'blockquote'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'):
            self.skip += 1
        elif tag in self.BLOCK:
            self.parts.append('\n')

    def handle_endtag(self, tag):
        if tag in ('script', 'style') and self.skip:
            self.skip -= 1
        elif tag in self.BLOCK:
            self.parts.append('\n')

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def strip_gutenberg(text):
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    m = START.search(text)
    if m:
        text = text[text.index('\n', m.end()) + 1:]
    m = END.search(text)
    if m:
        text = text[:m.start()]
    return text


LIGATURES = {'æ': 'ae', 'Æ': 'AE', 'œ': 'oe', 'Œ': 'OE', 'ß': 'ss', 'ﬁ': 'fi', 'ﬂ': 'fl', 'ﬀ': 'ff',
             '\u2018': "'", '\u2019': "'", '\u201c': '"', '\u201d': '"', '\u2013': '-', '\u2014': '--',
             '\u2026': '...', '\u00a0': ' ', '\u00ad': ''}


def ascii_only(text):
    """Keep printable ASCII and newlines. Accents are decomposed (e -> e); ligatures and
    typographic marks are mapped; anything else (Greek, symbols) is dropped and counted by the caller."""
    for src, dst in LIGATURES.items():
        text = text.replace(src, dst)
    text = unicodedata.normalize('NFKD', text)
    text = ''.join(ch for ch in text if not unicodedata.combining(ch))
    return ''.join(ch for ch in text if ch == '\n' or 32 <= ord(ch) < 127 or ch == '\t')


def normalize(text):
    text = ascii_only(text).replace('\t', ' ')
    text = re.sub(r'[ ]+\n', '\n', text)
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip() + '\n'


def fetch(url, cache):
    cache.parent.mkdir(parents=True, exist_ok=True)
    if not cache.exists():
        req = urllib.request.Request(url, headers={'User-Agent': 'corpus_public/1'})
        with urllib.request.urlopen(req, timeout=300) as response, cache.open('wb') as out:
            while chunk := response.read(1 << 20):
                out.write(chunk)
    return cache.read_bytes()


def member_bytes(archive, member):
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        return tar.extractfile(member).read()


def convert(src, raw):
    """Return normalized UTF-8 text for one source."""
    if src['id'] == 'kjv':
        books = json.loads(raw.decode('utf8'))
        lines = []
        for book in books:
            for c, verses in enumerate(book['chapters'], 1):
                for v, verse in enumerate(verses, 1):
                    lines.append(f"{book['name']} {c}:{v} {verse}")
        return normalize('\n'.join(lines))
    if src.get('html'):
        parser = _Text()
        parser.feed(raw.decode('utf8', errors='replace'))
        return normalize(strip_gutenberg(''.join(parser.parts)))
    return normalize(strip_gutenberg(raw.decode('utf8', errors='replace')))


def source_bytes(src, raw_dir):
    """Download (cached) and return the raw member bytes."""
    if 'url' in src:
        archive = fetch(src['url'], raw_dir / (src['id'] + '.tgz'))
        return member_bytes(archive, src['member'])
    archive = fetch(GITENBERG.format(repo=src['repo']), raw_dir / (src['repo'] + '.tgz'))
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        members = [m for m in tar.getmembers() if m.isfile()]
        if src.get('member'):
            match = [m for m in members if m.name.endswith('/' + src['member'])]
            if not match:
                raise SystemExit(f"{src['id']}: {src['member']} not in archive")
        else:
            # main book: largest top-level .txt, else the largest HTML file
            match = sorted([m for m in members if m.name.count('/') == 1 and m.name.endswith('.txt')
                            and not re.search(r'(CONTRIBUTING|README|LICENSE)', m.name)], key=lambda m: -m.size)
            if not match:
                src['html'] = True
                match = sorted([m for m in members if m.name.endswith(('.htm', '.html'))], key=lambda m: -m.size)
            if not match:
                raise SystemExit(f"{src['id']}: no text found in archive")
        src['_picked'] = match[0].name.split('/', 1)[-1]
        return tar.extractfile(match[0]).read()


BLOCK_CHARS = 3000


def blocks(text):
    """Split text into roughly BLOCK_CHARS pieces on line boundaries."""
    out, current, size = [], [], 0
    for line in text.splitlines(keepends=True):
        current.append(line)
        size += len(line)
        if size >= BLOCK_CHARS:
            out.append(''.join(current))
            current, size = [], 0
    if current:
        out.append(''.join(current))
    return out


def split_of(key, index):
    """Held-out blocks are about 10% of each source, chosen by hash of (source, block index)."""
    digest = hashlib.sha256(f'{key}:{index}'.encode('utf8')).digest()
    return 'val' if int.from_bytes(digest[:4], 'big') % 10 == 0 else 'train'


def build(out):
    raw_dir = out / 'raw'
    entries = []
    for src in SOURCES:
        raw = source_bytes(src, raw_dir)
        text = convert(src, raw)
        pieces = {'train': [], 'val': []}
        for index, block in enumerate(blocks(text)):
            pieces[split_of(src['id'], index)].append(block)
        for split in ('train', 'val'):
            body = '\n'.join(pieces[split])
            shard = out / split / (src['id'] + '.txt')
            shard.parent.mkdir(parents=True, exist_ok=True)
            shard.write_text(body, encoding='utf8')
            entries.append(dict(id=src['id'], subject=src['subject'], title=src['title'], license=src['license'],
                                source=src.get('url') or GITENBERG.format(repo=src['repo']) + ' :: ' + src.get('_picked', src.get('member') or ''),
                                split=split, shard=f"{split}/{src['id']}.txt", blocks=len(pieces[split]),
                                characters=len(body), sha256=hashlib.sha256(body.encode('utf8')).hexdigest()))
        print(f"{src['id']:24s} train {sum(len(b) for b in pieces['train']):>10,}  val {sum(len(b) for b in pieces['val']):>9,}  {src['subject']}", flush=True)
    manifest = dict(
        split_rule=f'{BLOCK_CHARS}-char line-aligned blocks; block i is held out when sha256("<id>:<i>") % 10 == 0',
        sources=entries,
        totals={s: dict(files=sum(1 for e in entries if e['split'] == s),
                        characters=sum(e['characters'] for e in entries if e['split'] == s)) for s in ('train', 'val')})
    (out / 'manifest.json').write_text(json.dumps(manifest, indent=1), encoding='utf8')
    return manifest


def verify(out):
    manifest = json.loads((out / 'manifest.json').read_text(encoding='utf8'))
    problems = []
    for e in manifest['sources']:
        path = out / e['shard']
        if not path.exists():
            problems.append(f"missing {e['shard']}")
        elif hashlib.sha256(path.read_bytes()).hexdigest() != e['sha256']:
            problems.append(f"changed {e['shard']}")
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--out', type=Path, default=HERE.parent / 'data' / 'public-corpus')
    parser.add_argument('--verify', action='store_true')
    args = parser.parse_args()
    if args.verify:
        problems = verify(args.out)
        print('\n'.join(problems) or 'verified')
        sys.exit(1 if problems else 0)
    build(args.out)


if __name__ == '__main__':
    main()
