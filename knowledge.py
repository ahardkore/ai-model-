"""Rebuildable SQLite full-text document index and session-specific corrections."""
import argparse
import re
import sqlite3
from contextlib import closing
from pathlib import Path

CHUNK = 800
# Han, Kana and other scripts written without spaces between words. FTS5's
# default tokenizer would index a whole run of them as one token, so searching
# for any word inside a sentence found nothing. Such runs are indexed as
# overlapping character pairs instead. Hangul is space-separated, so it is left
# to the ordinary word tokenizer.
UNSPACED = r'\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff'
_RUN = re.compile(rf'[{UNSPACED}]+|(?:(?![{UNSPACED}])\w)+')
_UNSPACED = re.compile(rf'[{UNSPACED}]')
_SENTENCE = re.compile(r'[^.!?。！？]*[.!?。！？]+|[^.!?。！？]+')
_SOFT_BREAK = re.compile(r'[\s,，、;；:：]')


def _groups(text):
    """Each word as one group of index tokens; an unspaced run as its character pairs."""
    groups = []
    for run in _RUN.findall(text.casefold()):
        if _UNSPACED.match(run):
            groups.append([run[i:i+2] for i in range(len(run)-1)] or [run])
        else:
            groups.append([run])
    return groups


def _index_text(text):
    return ' '.join(token for group in _groups(text) for token in group)


OVERLAP = 120  # characters repeated at a forced cut so a phrase across it is still found


def _cut(text, size):
    """Cut an over-long sentence at its last soft break, or at the limit if it has none.

    Each piece after the first starts with about OVERLAP characters of the
    previous piece, on a word boundary, so a phrase across a cut stays whole
    in at least one piece."""
    pieces = []
    tail = ''
    while len(text) > size:
        room = size - (len(tail) + 1 if tail else 0)
        breaks = [m.end() for m in _SOFT_BREAK.finditer(text[:room])]
        cut = breaks[-1] if breaks and breaks[-1] >= room // 2 else room
        body = text[:cut].strip()
        if body:
            pieces.append((tail + ' ' + body).strip() if tail else body)
        tail = _overlap_tail(body)
        text = text[cut:].strip()
    if text:
        pieces.append((tail + ' ' + text).strip() if tail else text)
    return pieces


def _overlap_tail(piece):
    """The last OVERLAP characters of `piece`, starting at a word boundary."""
    if len(piece) <= OVERLAP:
        return piece
    start = len(piece) - OVERLAP
    space = piece.find(' ', start)
    return piece[space + 1:] if space != -1 else piece[start:]


def chunks(text, size=CHUNK):
    """Pack whole sentences into chunks of at most `size` characters.

    Sentences stay whole unless one is longer than the limit by itself, so a
    phrase inside a sentence is never split across two chunks."""
    out = []
    for paragraph in re.split(r'\n\s*\n', text):
        current = ''
        for sentence in _SENTENCE.findall(paragraph):
            sentence = sentence.strip()
            if not sentence:
                continue
            if len(sentence) > size:
                if current:
                    out.append(current)
                    current = ''
                out.extend(_cut(sentence, size))
            elif current and len(current) + 1 + len(sentence) <= size:
                current += ' ' + sentence
            else:
                if current:
                    out.append(current)
                    # carry the last sentence forward so a phrase across the cut stays whole
                    last = _SENTENCE.findall(current)[-1].strip()
                    if len(last) + 1 + len(sentence) <= size:
                        current = last + ' ' + sentence
                        continue
                current = sentence
        if current:
            out.append(current)
    return out


def rebuild(folder, database, semantic=False, skipped=None):
    """Index .txt and .md files; return the number of chunks written.

    A file that cannot be read as UTF-8 (or at all) is skipped rather than
    aborting the rebuild. Its relative name is appended to `skipped` if given."""
    if not folder.is_dir():
        raise ValueError('Expected a document directory')
    count = 0
    with closing(sqlite3.connect(database)) as db, db:
        # The index is rebuildable; dropping it lets the schema change without migration.
        db.execute('DROP TABLE IF EXISTS docs')
        db.execute('CREATE VIRTUAL TABLE docs USING fts5(source UNINDEXED, body UNINDEXED, words)')
        for path in sorted(folder.rglob('*')):
            if path.suffix.lower() not in ('.txt', '.md') or not path.is_file() or path.is_symlink():
                continue
            source = str(path.relative_to(folder))
            try:
                text = path.read_text(encoding='utf8')
            except (UnicodeDecodeError, OSError):
                if skipped is not None:
                    skipped.append(source)
                continue
            for body in chunks(text):
                db.execute('INSERT INTO docs VALUES (?,?,?)', (source, body, _index_text(body)))
                count += 1
        if semantic:
            from semantic import build
            build(db)
        else:
            db.execute('DROP TABLE IF EXISTS passages')
            db.execute('DROP TABLE IF EXISTS concepts')
    return count


def search(database, query, *, limit=3, all_terms=False, semantic=True):
    if type(limit) is not int or not 1 <= limit <= 30:
        raise ValueError('Index search limit must be 1–30.')
    if type(all_terms) is not bool or type(semantic) is not bool:
        raise ValueError('all_terms and semantic must be true or false.')
    terms = list(dict.fromkeys(tuple(group) for group in _groups(query)))[:16]
    if not terms or not Path(database).is_file():
        return []
    # A word is one token; an unspaced run is a phrase of its character pairs.
    expr = (' AND ' if all_terms else ' OR ').join('"' + ' '.join(term) + '"' for term in terms)
    with closing(sqlite3.connect(database)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='docs'").fetchone():
            return []
        lexical = db.execute('SELECT source,body FROM docs WHERE docs MATCH ? ORDER BY rank LIMIT ?', (expr,limit)).fetchall()
        if semantic and db.execute("SELECT 1 FROM sqlite_master WHERE name='concepts'").fetchone():
            from semantic import rank
            related = rank(db,query,limit=limit)
            scores = {}
            for hits in (lexical,related):
                for i,row in enumerate(hits):
                    scores[row] = scores.get(row,0)+1/(i+1)
            return sorted(scores,key=scores.get,reverse=True)[:limit]
        return lexical


def correction(database, session, text):
    command, _, payload = text.partition(' ')
    command = command.lower()
    with closing(sqlite3.connect(database)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS facts(session TEXT, question TEXT, answer TEXT, PRIMARY KEY(session,question))')
        if command == '/teach':
            question, _, answer = payload.partition('=')
            if not question.strip() or not answer.strip():
                raise ValueError('Use /teach question = answer')
            db.execute('INSERT OR REPLACE INTO facts VALUES (?,?,?)', (session, question.strip().casefold(), answer.strip()))
            return 'Saved for this session.'
        if command == '/forget':
            removed = db.execute('DELETE FROM facts WHERE session=? AND question=?', (session, payload.strip().casefold()))
            return 'Forgotten.' if removed.rowcount else 'No saved answer.'
        row = db.execute('SELECT answer FROM facts WHERE session=? AND question=?', (session, text.casefold())).fetchone()
        return row[0] if row else None


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--database', default='knowledge.db')
    parser.add_argument('--semantic',action='store_true')
    args = parser.parse_args()
    print(rebuild(args.folder, args.database, args.semantic), 'passages indexed')


def excerpts(database, question):
    """Select matching sentences, citing the files rather than generating claims."""
    stop = set('a an the what is are how many can i my do does in of to for where when on and about tell me please'.split())
    words = set()
    for group in _groups(question):
        if len(group) == 1 and group[0] in stop:
            continue
        words.update(group)
    if not words:
        return ''
    ranked = []
    for source, body in search(database, ' '.join(sorted(words))):
        for sentence in re.split(r'(?<=[.!?])\s+|\n+', body):
            score = len(words.intersection(_index_text(sentence).split()))
            if score:
                ranked.append((score, source, sentence))
    lines = []
    for _, source, sentence in sorted(ranked, key=lambda item: -item[0]):
        line = f'“{sentence}” [{source}]'
        if line not in lines:
            lines.append(line)
    return '\n'.join(lines[:3])
