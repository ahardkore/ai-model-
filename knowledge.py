"""Rebuildable SQLite full-text document index and session-specific corrections."""
import argparse
import re
import sqlite3
from contextlib import closing
from pathlib import Path


def rebuild(folder, database, semantic=False):
    if not folder.is_dir():
        raise ValueError('Expected a document directory')
    count = 0
    with closing(sqlite3.connect(database)) as db, db:
        db.execute('CREATE VIRTUAL TABLE IF NOT EXISTS docs USING fts5(source UNINDEXED, body)')
        db.execute('DELETE FROM docs')
        for path in sorted(folder.rglob('*')):
            if path.suffix.lower() not in ('.txt', '.md') or not path.is_file() or path.is_symlink():
                continue
            source = str(path.relative_to(folder))
            for paragraph in re.split(r'\n\s*\n', path.read_text(encoding='utf8')):
                for i in range(0, len(paragraph), 800):
                    body = paragraph[i:i+800].strip()
                    if body:
                        db.execute('INSERT INTO docs VALUES (?,?)', (source, body))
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
    terms = list(dict.fromkeys(re.findall(r'\w+', query.casefold())))[:16]
    if not terms or not Path(database).is_file():
        return []
    expr = (' AND ' if all_terms else ' OR ').join(f'"{term}"' for term in terms)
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
    words = set(re.findall(r'\w+', question.casefold())) - set(
        'a an the what is are how many can i my do does in of to for where when on and about tell me please'.split())
    if not words:
        return ''
    ranked = []
    for source, body in search(database, ' '.join(sorted(words))):
        for sentence in re.split(r'(?<=[.!?])\s+|\n+', body):
            score = len(words.intersection(re.findall(r'\w+', sentence.casefold())))
            if score:
                ranked.append((score, source, sentence))
    lines = []
    for _, source, sentence in sorted(ranked, key=lambda item: -item[0]):
        line = f'“{sentence}” [{source}]'
        if line not in lines:
            lines.append(line)
    return '\n'.join(lines[:3])
