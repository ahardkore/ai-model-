"""Fetch public-domain books for the offline library.

Source: GITenberg, a GitHub organisation that mirrors Project Gutenberg texts, one repository per book.
Only the plain-text file of each book is downloaded (through the GitHub API, via gh), not the images.
The Project Gutenberg header and licence footer are removed. Output goes to the public corpus data folder,
which is not in git:

    books/<slug>.txt      plain text, UTF-8
    books/catalog.json    title, author, subject, licence, size and source for each book

Run it again to add books or to retry any that failed. Existing books are skipped.

    python fetch_books.py [--out DIR]
"""
import argparse
import json
import re
import subprocess
from pathlib import Path

DEFAULT_OUT = Path(__file__).resolve().parent.parent / 'data' / 'public-corpus' / 'books'
LICENCE = 'Public domain (United States), Project Gutenberg'

# (title as it appears on the book, author, subject)
CURATED = [
    ('Adventures of Huckleberry Finn', 'Mark Twain', 'fiction'),
    ('The Adventures of Tom Sawyer', 'Mark Twain', 'fiction'),
    ('Pride and Prejudice', 'Jane Austen', 'fiction'),
    ('Emma', 'Jane Austen', 'fiction'),
    ('Sense and Sensibility', 'Jane Austen', 'fiction'),
    ('Moby Dick', 'Herman Melville', 'fiction'),
    ('Frankenstein', 'Mary Shelley', 'fiction'),
    ('Dracula', 'Bram Stoker', 'fiction'),
    ("Alice's Adventures in Wonderland", 'Lewis Carroll', 'fiction'),
    ('Through the Looking-Glass', 'Lewis Carroll', 'fiction'),
    ('Treasure Island', 'Robert Louis Stevenson', 'fiction'),
    ('The Strange Case of Dr Jekyll and Mr Hyde', 'Robert Louis Stevenson', 'fiction'),
    ('The Time Machine', 'H. G. Wells', 'fiction'),
    ('The War of the Worlds', 'H. G. Wells', 'fiction'),
    ('The Invisible Man', 'H. G. Wells', 'fiction'),
    ('The Call of the Wild', 'Jack London', 'fiction'),
    ('White Fang', 'Jack London', 'fiction'),
    ('Little Women', 'Louisa May Alcott', 'fiction'),
    ('A Tale of Two Cities', 'Charles Dickens', 'fiction'),
    ('Great Expectations', 'Charles Dickens', 'fiction'),
    ('Oliver Twist', 'Charles Dickens', 'fiction'),
    ('A Christmas Carol', 'Charles Dickens', 'fiction'),
    ('The Scarlet Letter', 'Nathaniel Hawthorne', 'fiction'),
    ('The Last of the Mohicans', 'James Fenimore Cooper', 'fiction'),
    ('Robinson Crusoe', 'Daniel Defoe', 'fiction'),
    ("Gulliver's Travels", 'Jonathan Swift', 'fiction'),
    ("Uncle Tom's Cabin", 'Harriet Beecher Stowe', 'fiction'),
    ('The Count of Monte Cristo', 'Alexandre Dumas', 'fiction'),
    ('The Three Musketeers', 'Alexandre Dumas', 'fiction'),
    ('Around the World in Eighty Days', 'Jules Verne', 'fiction'),
    ('Twenty Thousand Leagues Under the Sea', 'Jules Verne', 'fiction'),
    ('The Hound of the Baskervilles', 'Arthur Conan Doyle', 'fiction'),
    ('A Study in Scarlet', 'Arthur Conan Doyle', 'fiction'),
    ('The Adventures of Sherlock Holmes', 'Arthur Conan Doyle', 'fiction'),
    ('The Wind in the Willows', 'Kenneth Grahame', 'fiction'),
    ('Peter Pan', 'J. M. Barrie', 'fiction'),
    ('The Secret Garden', 'Frances Hodgson Burnett', 'fiction'),
    ('Black Beauty', 'Anna Sewell', 'fiction'),
    ('The Jungle Book', 'Rudyard Kipling', 'fiction'),
    ('Heart of Darkness', 'Joseph Conrad', 'fiction'),
    ('Wuthering Heights', 'Emily Bronte', 'fiction'),
    ('Jane Eyre', 'Charlotte Bronte', 'fiction'),
    ('The Picture of Dorian Gray', 'Oscar Wilde', 'fiction'),
    ("Aesop's Fables", 'Aesop', 'fiction'),
    ("Grimm's Fairy Tales", 'Jacob and Wilhelm Grimm', 'fiction'),
    ("Andersen's Fairy Tales", 'Hans Christian Andersen', 'fiction'),
    ('Don Quixote', 'Miguel de Cervantes', 'fiction'),
    ("Pilgrim's Progress", 'John Bunyan', 'classic'),
    ('The Prince', 'Niccolo Machiavelli', 'classic'),
    ('Meditations', 'Marcus Aurelius', 'classic'),
    ('Walden and On the Duty of Civil Disobedience', 'Henry David Thoreau', 'classic'),
    ('Common Sense', 'Thomas Paine', 'classic'),
    ('The Autobiography of Benjamin Franklin', 'Benjamin Franklin', 'classic'),
    ('Narrative of the Life of Frederick Douglass', 'Frederick Douglass', 'classic'),
    ('The Republic', 'Plato', 'classic'),
    ('The Odyssey', 'Homer', 'classic'),
    ('The Iliad', 'Homer', 'classic'),
]

# A second list of 100 titles, added to reach a larger library. Subjects: fiction, classic, history, military,
# medical, outdoors, science, philosophy, theology, poetry, children. Excluded on purpose: firearm making,
# explosives, poisons, drugs, spirits and recipes with alcohol.
MORE = [
    ("A Connecticut Yankee in King Arthur's Court", 'Mark Twain', 'fiction'),
    ('The Innocents Abroad', 'Mark Twain', 'classic'),
    ('Roughing It', 'Mark Twain', 'classic'),
    ('The Hunchback of Notre-Dame', 'Victor Hugo', 'fiction'),
    ('Les Miserables', 'Victor Hugo', 'fiction'),
    ('Anna Karenina', 'Leo Tolstoy', 'fiction'),
    ('War and Peace', 'Leo Tolstoy', 'fiction'),
    ('Crime and Punishment', 'Fyodor Dostoevsky', 'fiction'),
    ('The Brothers Karamazov', 'Fyodor Dostoevsky', 'fiction'),
    ('Madame Bovary', 'Gustave Flaubert', 'fiction'),
    ('Dead Souls', 'Nikolai Gogol', 'fiction'),
    ('Persuasion', 'Jane Austen', 'fiction'),
    ('Northanger Abbey', 'Jane Austen', 'fiction'),
    ('Mansfield Park', 'Jane Austen', 'fiction'),
    ('Middlemarch', 'George Eliot', 'fiction'),
    ('Vanity Fair', 'William Makepeace Thackeray', 'fiction'),
    ('Silas Marner', 'George Eliot', 'fiction'),
    ('Adam Bede', 'George Eliot', 'fiction'),
    ('The Mill on the Floss', 'George Eliot', 'fiction'),
    ("Tess of the d'Urbervilles", 'Thomas Hardy', 'fiction'),
    ('Far from the Madding Crowd', 'Thomas Hardy', 'fiction'),
    ('The Mayor of Casterbridge', 'Thomas Hardy', 'fiction'),
    ('Ivanhoe', 'Walter Scott', 'fiction'),
    ('Rob Roy', 'Walter Scott', 'fiction'),
    ('Kidnapped', 'Robert Louis Stevenson', 'fiction'),
    ('Lorna Doone', 'R. D. Blackmore', 'fiction'),
    ('The Red Badge of Courage', 'Stephen Crane', 'military'),
    ('The Jungle', 'Upton Sinclair', 'fiction'),
    ('Ethan Frome', 'Edith Wharton', 'fiction'),
    ('The Awakening', 'Kate Chopin', 'fiction'),
    ('Sister Carrie', 'Theodore Dreiser', 'fiction'),
    ('The Phantom of the Opera', 'Gaston Leroux', 'fiction'),
    ('The Thirty-Nine Steps', 'John Buchan', 'fiction'),
    ('The Man Who Was Thursday', 'G. K. Chesterton', 'fiction'),
    ('The Great Gatsby', 'F. Scott Fitzgerald', 'fiction'),
    ('The Metamorphosis', 'Franz Kafka', 'fiction'),
    ('Beowulf', 'Anonymous', 'classic'),
    ('The Canterbury Tales', 'Geoffrey Chaucer', 'classic'),
    ('Paradise Lost', 'John Milton', 'poetry'),
    ('Hamlet', 'William Shakespeare', 'plays'),
    ('Macbeth', 'William Shakespeare', 'plays'),
    ('King Lear', 'William Shakespeare', 'plays'),
    ('Othello', 'William Shakespeare', 'plays'),
    ('Romeo and Juliet', 'William Shakespeare', 'plays'),
    ("A Midsummer Night's Dream", 'William Shakespeare', 'plays'),
    ('The Tempest', 'William Shakespeare', 'plays'),
    ('Leaves of Grass', 'Walt Whitman', 'poetry'),
    ('Poems by Emily Dickinson', 'Emily Dickinson', 'poetry'),
    ('Utopia', 'Thomas More', 'philosophy'),
    ('Leviathan', 'Thomas Hobbes', 'philosophy'),
    ('The Wealth of Nations', 'Adam Smith', 'economics'),
    ('On the Origin of Species', 'Charles Darwin', 'science'),
    ('The Descent of Man', 'Charles Darwin', 'science'),
    ('Confessions', 'Saint Augustine', 'theology'),
    ('Tao Te Ching', 'Lao Tzu', 'philosophy'),
    ('The Bhagavad Gita', 'Anonymous', 'theology'),
    ('The Art of War', 'Sun Tzu', 'military'),
    ('On War', 'Carl von Clausewitz', 'military'),
    ('Democracy in America', 'Alexis de Tocqueville', 'history'),
    ('The Federalist Papers', 'Hamilton, Madison and Jay', 'history'),
    ('The Souls of Black Folk', 'W. E. B. Du Bois', 'history'),
    ('Up From Slavery', 'Booker T. Washington', 'history'),
    ('The Communist Manifesto', 'Karl Marx and Friedrich Engels', 'history'),
    ('The Decline and Fall of the Roman Empire', 'Edward Gibbon', 'history'),
    ('History of the Peloponnesian War', 'Thucydides', 'history'),
    ('The History of Herodotus', 'Herodotus', 'history'),
    ("Plutarch's Lives", 'Plutarch', 'history'),
    ('Personal Memoirs of U. S. Grant', 'Ulysses S. Grant', 'history'),
    ('Memoirs of General W. T. Sherman', 'William T. Sherman', 'history'),
    ('The Gallic Wars', 'Julius Caesar', 'military'),
    ('The Annals of Imperial Rome', 'Tacitus', 'history'),
    ('Anabasis', 'Xenophon', 'military'),
    ('A Short History of the English People', 'J. R. Green', 'history'),
    ('The Story of Mankind', 'Hendrik Willem van Loon', 'history'),
    ('The Outline of History', 'H. G. Wells', 'history'),
    ('Relativity: The Special and General Theory', 'Albert Einstein', 'science'),
    ("Gray's Anatomy", 'Henry Gray', 'medical'),
    ('First Aid to the Injured', 'Anonymous', 'medical'),
    ('The Book of Woodcraft', 'Ernest Thompson Seton', 'outdoors'),
    ('Camping and Woodcraft', 'Horace Kephart', 'outdoors'),
    ('The Swiss Family Robinson', 'Johann David Wyss', 'survival'),
    ('Two Years Before the Mast', 'Richard Henry Dana', 'survival'),
    ('The Compleat Angler', 'Izaak Walton', 'outdoors'),
    ('The Deerslayer', 'James Fenimore Cooper', 'fiction'),
    ('Hunting Trips of a Ranchman', 'Theodore Roosevelt', 'outdoors'),
    ('Ranch Life and the Hunting Trail', 'Theodore Roosevelt', 'outdoors'),
    ('The Holy Bible, King James Version', 'Anonymous', 'theology'),
    ('The Imitation of Christ', 'Thomas a Kempis', 'theology'),
    ('The Analects of Confucius', 'Confucius', 'philosophy'),
    ('Phaedo', 'Plato', 'philosophy'),
    ('Discourse on Method', 'Rene Descartes', 'philosophy'),
    ('Essays: First Series', 'Ralph Waldo Emerson', 'philosophy'),
    ('Incidents in the Life of a Slave Girl', 'Harriet Jacobs', 'history'),
    ('Heidi', 'Johanna Spyri', 'children'),
    ('Anne of Green Gables', 'L. M. Montgomery', 'children'),
    ('The Wonderful Wizard of Oz', 'L. Frank Baum', 'children'),
    ('The Tale of Peter Rabbit', 'Beatrix Potter', 'children'),
    ('The Adventures of Pinocchio', 'Carlo Collodi', 'children'),
    ('Winnie-the-Pooh', 'A. A. Milne', 'children'),
    ('Ramona', 'Helen Hunt Jackson', 'fiction'),
]

# Replacement titles, used to reach 100 new books after the checked list above lost some entries to wrong matches.
# The fetch stops once 30 of these are in the library.
REPLACEMENTS = [
    ('The Pickwick Papers', 'Charles Dickens', 'fiction'),
    ('Bleak House', 'Charles Dickens', 'fiction'),
    ('David Copperfield', 'Charles Dickens', 'fiction'),
    ('Hard Times', 'Charles Dickens', 'fiction'),
    ('The Old Curiosity Shop', 'Charles Dickens', 'fiction'),
    ('Cranford', 'Elizabeth Gaskell', 'fiction'),
    ('North and South', 'Elizabeth Gaskell', 'fiction'),
    ('The Moonstone', 'Wilkie Collins', 'fiction'),
    ('The Woman in White', 'Wilkie Collins', 'fiction'),
    ('Carmilla', 'Sheridan Le Fanu', 'fiction'),
    ('The Turn of the Screw', 'Henry James', 'fiction'),
    ('The Portrait of a Lady', 'Henry James', 'fiction'),
    ('The Age of Innocence', 'Edith Wharton', 'fiction'),
    ("Pudd'nhead Wilson", 'Mark Twain', 'fiction'),
    ('Following the Equator', 'Mark Twain', 'classic'),
    ('Captains Courageous', 'Rudyard Kipling', 'fiction'),
    ('Kim', 'Rudyard Kipling', 'fiction'),
    ('The Riddle of the Sands', 'Erskine Childers', 'fiction'),
    ('Erewhon', 'Samuel Butler', 'fiction'),
    ('The Lost World', 'Arthur Conan Doyle', 'fiction'),
    ('From the Earth to the Moon', 'Jules Verne', 'fiction'),
    ('Journey to the Center of the Earth', 'Jules Verne', 'fiction'),
    ('Five Weeks in a Balloon', 'Jules Verne', 'fiction'),
    ('The Gilded Age', 'Mark Twain and Charles Dudley Warner', 'classic'),
    ('Barnaby Rudge', 'Charles Dickens', 'fiction'),
    ('Daisy Miller', 'Henry James', 'fiction'),
    ('The Ambassadors', 'Henry James', 'fiction'),
    ('Just So Stories', 'Rudyard Kipling', 'children'),
    ('Dr. Jekyll and Mr. Hyde and Other Stories', 'Robert Louis Stevenson', 'fiction'),
    ('The Strange Case of Dr Jekyll', 'Robert Louis Stevenson', 'fiction'),
]


GUTENBERG_START = re.compile(r'\*\*\*\s*START OF (?:THE|THIS) PROJECT GUTENBERG EBOOK[^\n]*\n', re.I)
GUTENBERG_END = re.compile(r'\*\*\*\s*END OF (?:THE|THIS) PROJECT GUTENBERG EBOOK', re.I)
# Credit and note lines that appear before the book starts in GITenberg/Gutenberg text files
CREDIT = re.compile(r'produced by|e-text prepared|proofreading|project gutenberg|transcriber|'
                    r'internet archive|online distributed|www\.gutenberg|gutenberg\.org|illustration:', re.I)
FOOTER = re.compile(r'end of (?:the |this )?project gutenberg', re.I)
TRANSCRIBER = re.compile(r"^\s*transcriber'?s? notes?:?\s*$", re.I | re.M)


def tokens(text):
    import unicodedata
    folded = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode('ascii')
    return re.findall(r'[a-z0-9]+', folded.replace("'", '').replace('\u2019', '').lower())


def repo_tokens(name):
    """Words of a repository name. 'Aesop-s-Fables' becomes ['aesops', 'fables'], like the title."""
    words = []
    for word in tokens(re.sub(r'_\d+$', '', name).replace('-', ' ')):
        if word == 's' and words:
            words[-1] += 's'
        else:
            words.append(word)
    return words


def gh(*args, raw=False):
    command = ['gh', 'api', *args]
    if raw:
        command += ['-H', 'Accept: application/vnd.github.raw']
    result = subprocess.run(command, capture_output=True, timeout=300)
    if result.returncode:
        raise RuntimeError(result.stderr.decode('utf8', 'replace').strip()[:300])
    return result.stdout


STOP_TITLE_WORDS = {'the', 'of', 'and', 'a', 'an', 'in', 'to', 'by'}


def candidates(title):
    """English editions of the title. First, repository names that start with the title words (ignoring a leading
    'The'). If none do, repository names that contain all of the title's main words, in any order."""
    wanted = tokens(title)
    variants = [wanted] + ([wanted[1:]] if wanted[:1] == ['the'] else [])
    query = ' '.join(wanted[:4])
    listing = gh('search/repositories', '-X', 'GET', '-f', f'q=org:GITenberg {query}', '-f', 'per_page=50',
                 '--jq', '.items[] | [.name, .default_branch] | @tsv')
    # A repository for one volume of a multi-volume set holds part of a book. Skip those, so a partial text
    # is never saved as the whole book.
    rows = [line.split('\t') for line in listing.decode('utf8').splitlines()
            if not re.search(r'(?:^|[-_])(?:v|vol|volume)[-_]?\d', line.split('\t')[0], re.I)]
    found = []
    for name, branch in rows:
        parts = repo_tokens(name)
        for words in ([parts] + ([parts[1:]] if parts[:1] == ['the'] else [])):
            for variant in variants:
                extra = len(words) - len(variant)
                if variant and words[:len(variant)] == variant and 0 <= extra <= 6:
                    found.append((extra, name, branch))
                    break
            else:
                continue
            break
    if not found:
        main_words = {w for w in wanted if w not in STOP_TITLE_WORDS and len(w) > 2}
        for name, branch in rows:
            parts = set(repo_tokens(name))
            if main_words and main_words <= parts:
                found.append((len(parts) - len(main_words), name, branch))
    return [(name, branch) for extra, name, branch in sorted(found)]


def text_parts(repo, branch):
    """The plain-text files of one edition. A book split into chunks is returned as its chunks, in order."""
    tree = json.loads(gh(f'repos/GITenberg/{repo}/git/trees/{branch}', '-X', 'GET', '-f', 'recursive=1'))
    files = [item for item in tree.get('tree', [])
             if item['type'] == 'blob' and item['path'].lower().endswith('.txt')
             and not re.search(r'readme|licen|images?/|old/', item['path'].lower())]
    groups = {}
    for item in files:
        groups.setdefault(item['path'].rpartition('/')[0], []).append(item)
    if not groups:
        return [], 0
    best = max(groups.values(), key=lambda items: sum(item.get('size', 0) for item in items))
    # Gutenberg mirrors often hold two copies of one book, e.g. 158-0.txt and 158.txt. Keep one per name,
    # the larger. Chunked books have different names (moby-000, moby-001 ...) and keep every chunk.
    unique = {}
    for item in best:
        stem = re.sub(r'(-0)?$', '', item['path'].rpartition('/')[2][:-4].lower())
        if stem not in unique or item.get('size', 0) > unique[stem].get('size', 0):
            unique[stem] = item
    parts = sorted(unique.values(), key=lambda item: item['path'])
    return parts, sum(item.get('size', 0) for item in parts)


def find_text(title):
    """The largest English edition of the title, as (repo, [blobs]). None when there is no English text.

    Each candidate is checked by reading its first part, so a translation is never chosen just for being larger.
    """
    best = None
    for repo, branch in candidates(title):
        parts, size = text_parts(repo, branch)
        if not parts or (best is not None and size <= best[2]):
            continue
        sample = gh(f'repos/GITenberg/{repo}/git/blobs/{parts[0]["sha"]}', '-X', 'GET', raw=True)
        if english(clean(sample, title)):
            best = (repo, parts, size)
    return best and best[:2]


def clean(raw, title=''):
    """Plain book text with the Project Gutenberg boilerplate removed.

    Removes the credit and transcriber lines before the book, the Gutenberg licence block after it,
    and transcriber notes at the end. Lines are normalised to LF.
    """
    text = raw.decode('utf-8-sig', errors='replace') if isinstance(raw, bytes) else raw
    text = text.replace('\r\n', '\n').replace('\r', '\n').replace('\xa0', ' ')
    start = GUTENBERG_START.search(text)
    if start:
        text = text[start.end():]
    end = GUTENBERG_END.search(text)
    if end:
        text = text[:end.start()]
    footer = FOOTER.search(text)
    if footer and footer.start() > len(text) * 0.8:
        text = text[:footer.start()]
    # Header: if credit lines come first, start at the first line that carries the title
    head = text[:4000]
    if CREDIT.search(head):
        key = ''.join(tokens(title))[:18]
        pos = None
        if key:
            flat = re.sub(r'[^a-z]', '', text.lower())
            hit = flat.find(key)
            if hit != -1 and hit < len(flat) * 0.1:
                pos = line_of_flat_offset(text, hit)
        if pos is not None:
            text = text[pos:]
        else:
            # no title found: drop the leading paragraphs that are credit lines
            paragraphs = re.split(r'\n\s*\n', text, maxsplit=40)
            kept = 0
            while kept < len(paragraphs) - 1 and CREDIT.search(paragraphs[kept]):
                kept += 1
            text = '\n\n'.join(paragraphs[kept:])
    # Transcriber notes at the end of the book
    tail_at = None
    for match in TRANSCRIBER.finditer(text):
        if match.start() > len(text) * 0.8:
            tail_at = match.start()
            break
    if tail_at is not None:
        text = text[:tail_at]
    text = re.sub(r'\n{4,}', '\n\n\n', text)
    return text.strip() + '\n'


def line_of_flat_offset(text, flat_index):
    """Position in text where the letters-only index flat_index falls, at the start of its line."""
    seen = -1
    for i, ch in enumerate(text):
        if ch.isalpha():
            seen += 1
            if seen == flat_index:
                line_start = text.rfind('\n', 0, i) + 1
                return line_start
    return None


def english(text):
    words = tokens(text[:50000])
    return len(words) > 200 and words.count('the') / len(words) > 0.02


def slug(title):
    return re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-')


def fetch(out, books=None, limit=None):
    out.mkdir(parents=True, exist_ok=True)
    catalog_path = out / 'catalog.json'
    catalog = json.loads(catalog_path.read_text(encoding='utf8')) if catalog_path.exists() else []
    known = {entry['id'] for entry in catalog}
    failed = []
    added = 0
    for title, author, subject in (books or CURATED):
        if limit is not None and added >= limit:
            break
        book_id = slug(title)
        if book_id in known:
            print('have', title)
            continue
        try:
            found = find_text(title)
            if not found:
                failed.append((title, 'no English edition with text found'))
                print('no edition', title)
                continue
            repo, parts = found
            raw = b'\n\n'.join(gh(f'repos/GITenberg/{repo}/git/blobs/{part["sha"]}', '-X', 'GET', raw=True)
                               for part in parts)
            text = clean(raw, title)
            if not english(text):
                failed.append((title, f'{repo} is not English'))
                print('not english', title, repo)
                continue
            (out / f'{book_id}.txt').write_text(text, encoding='utf8')
            catalog.append(dict(id=book_id, title=title, author=author, subject=subject, license=LICENCE,
                                characters=len(text), shard=f'books/{book_id}.txt', source=f'GITenberg/{repo}'))
            known.add(book_id)
            added += 1
            catalog_path.write_text(json.dumps(catalog, indent=1, ensure_ascii=False), encoding='utf8')
            print('ok', title, len(text))
        except Exception as error:  # one failed book must not stop the rest
            failed.append((title, str(error)[:120]))
            print('error', title, str(error)[:120])
    print(f'{len(catalog)} books in {out}; {len(failed)} not fetched')
    for title, reason in failed:
        print(' -', title, ':', reason)
    return catalog


def reclean(out):
    """Run the boilerplate cleaner again over the books already on disk, and update the catalog sizes."""
    catalog_path = out / 'catalog.json'
    catalog = json.loads(catalog_path.read_text(encoding='utf8'))
    for entry in catalog:
        if entry.get('source', '').startswith('openstax/'):
            continue  # OpenStax text is already clean; the Gutenberg cleaner must not touch it
        path = out / entry['shard'].replace('books/', '', 1)
        text = clean(path.read_text(encoding='utf8'), entry['title'])
        path.write_text(text, encoding='utf8')
        entry['characters'] = len(text)
    catalog_path.write_text(json.dumps(catalog, indent=1, ensure_ascii=False), encoding='utf8')
    print('recleaned', len(catalog), 'books')
    return catalog


# ---- OpenStax textbooks (CC BY 4.0). Each repository holds the book as CNXML modules in table-of-contents order.
OPENSTAX_LICENCE = 'CC BY 4.0 (OpenStax)'
OPENSTAX = [
    # (repository, collection file, subject)
    ('osbooks-physics', 'physics.collection.xml', 'education'),
    ('osbooks-statistics', 'statistics.collection.xml', 'education'),
    ('osbooks-introduction-business', 'introduction-business-2e.collection.xml', 'education'),
    ('osbooks-introduction-intellectual-property', 'introduction-intellectual-property.collection.xml', 'education'),
    ('osbooks-life-liberty-and-pursuit-happiness', 'life-liberty-and-pursuit-happiness.collection.xml', 'education'),
]
SKIP_TAGS = {'teacher-support', 'exercises', 'figure', 'image', 'table', 'media', 'caption', 'footnote', 'glossary', 'problem', 'solution'}


def _local(tag):
    return tag.split('}')[-1]


def cnxml_text(xml_text, fallback_title=''):
    """Plain text of one CNXML module: headings, paragraphs and list items, in order."""
    import xml.etree.ElementTree as ET
    root = ET.fromstring(xml_text)
    lines = []

    def text_of(el):
        return re.sub(r'\s+', ' ', ''.join(el.itertext())).strip()

    def walk(el, parent):
        tag = _local(el.tag)
        if tag in SKIP_TAGS or 'teacher' in (el.get('class') or '').lower():
            return
        if tag == 'title':
            if parent in ('section', 'note', 'example', 'key-concepts', 'learning-objectives'):
                lines.append('')
                lines.append('## ' + text_of(el))
            return
        if tag == 'para':
            if text_of(el):
                lines.append(text_of(el))
            return
        if tag == 'item':
            if text_of(el):
                lines.append('- ' + text_of(el))
            return
        for child in el:
            walk(child, tag)

    content = next((el for el in root.iter() if _local(el.tag) == 'content'), root)
    title = next((el for el in root.iter() if _local(el.tag) == 'title'), None)
    if title is not None and text_of(title):
        lines.append('## ' + text_of(title))
    elif fallback_title:
        lines.append('## ' + fallback_title)
    walk(content, 'document')
    text = '\n'.join(lines)
    text = re.sub(r'</?(?:i|b|em|strong|u|sup|sub|span|br|a)(?:\s[^>]*)?/?>', '', text)  # embedded HTML
    return re.sub(r'\n{3,}', '\n\n', text).strip() + '\n'


def openstax_modules(repo, collection):
    """Module ids in the order the table of contents lists them."""
    xml = gh(f'repos/openstax/{repo}/contents/collections/{collection}', '-X', 'GET', raw=True).decode('utf8')
    seen, order = set(), []
    for doc in re.findall(r'document="(m\w+)"', xml):
        if doc not in seen:
            seen.add(doc)
            order.append(doc)
    return order, xml


def fetch_openstax(out, repo, collection, subject, catalog, catalog_path, known):
    import xml.etree.ElementTree as ET
    book_id = repo.replace('osbooks-', '')
    if book_id in known:
        print('have', repo)
        return
    modules, collection_xml = openstax_modules(repo, collection)
    root = ET.fromstring(collection_xml.encode('utf8'))
    title = next((el.text.strip() for el in root.iter() if _local(el.tag) == 'title' and el.text), repo)
    parts = []
    for number, module in enumerate(modules, 1):
        xml = gh(f'repos/openstax/{repo}/contents/modules/{module}/index.cnxml', '-X', 'GET', raw=True)
        parts.append(cnxml_text(xml.decode('utf8'), fallback_title=module))
        if number % 50 == 0:
            print(f'  {repo}: {number}/{len(modules)} modules')
    text = '\n\n'.join(parts)
    text = text.replace('\xa0', ' ').replace('\r\n', '\n')
    if not english(text):
        raise ValueError(f'{repo} did not come out as English text')
    (out / f'{book_id}.txt').write_text(text, encoding='utf8')
    catalog.append(dict(id=book_id, title=title, author='OpenStax', subject=subject, license=OPENSTAX_LICENCE,
                        characters=len(text), shard=f'books/{book_id}.txt', source=f'openstax/{repo}'))
    known.add(book_id)
    catalog_path.write_text(json.dumps(catalog, indent=1, ensure_ascii=False), encoding='utf8')
    print('ok', title, len(modules), 'modules', len(text), 'chars')


def fetch_openstax_all(out, only=None):
    out.mkdir(parents=True, exist_ok=True)
    catalog_path = out / 'catalog.json'
    catalog = json.loads(catalog_path.read_text(encoding='utf8')) if catalog_path.exists() else []
    known = {entry['id'] for entry in catalog}
    for repo, collection, subject in OPENSTAX:
        if only and repo not in only:
            continue
        try:
            fetch_openstax(out, repo, collection, subject, catalog, catalog_path, known)
        except Exception as error:
            print('error', repo, str(error)[:200])
    return catalog


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--out', type=Path, default=DEFAULT_OUT)
    parser.add_argument('--reclean', action='store_true', help='clean the books already on disk again')
    parser.add_argument('--more', action='store_true', help='fetch the second list of 100 titles')
    parser.add_argument('--replacements', action='store_true', help='fetch replacement titles until 30 are added')
    parser.add_argument('--openstax', action='store_true', help='fetch the OpenStax textbooks (CC BY 4.0)')
    args = parser.parse_args()
    if args.reclean:
        reclean(args.out)
    elif args.more:
        fetch(args.out, MORE)
    elif args.replacements:
        fetch(args.out, REPLACEMENTS, limit=30)
    elif args.openstax:
        fetch_openstax_all(args.out)
    else:
        fetch(args.out)
