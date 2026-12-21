import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import library_reader as lr


def make_corpus(folder):
    train = folder / 'train'
    train.mkdir()
    (train / 'water.txt').write_text('Boil water for one minute. ' * 2000, encoding='utf8')   # about 54,000 characters
    (train / 'short.txt').write_text('A short text about fire.', encoding='utf8')
    (folder / 'raw').mkdir()
    (folder / 'raw' / 'secret.txt').write_text('not for reading', encoding='utf8')
    manifest = {'split_rule': 'by source', 'totals': {}, 'sources': [
        dict(id='water', title='Water book', subject='sanitation', license='PD', split='train', shard='train/water.txt', characters=54000),
        dict(id='water', title='Water book', subject='sanitation', license='PD', split='val', shard='val/water.txt', characters=54000),
        dict(id='short', title='Fire notes', subject='homesteading', license='PD', split='train', shard='train/short.txt', characters=25),
    ]}
    (folder / 'manifest.json').write_text(json.dumps(manifest), encoding='utf8')


def make_books(path):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('CREATE TABLE books(id INTEGER PRIMARY KEY AUTOINCREMENT, session TEXT, name TEXT, digest TEXT, parts INTEGER, chars INTEGER, examples INTEGER, UNIQUE(session,digest))')
        db.execute("CREATE VIRTUAL TABLE book_text USING fts5(session UNINDEXED, book UNINDEXED, seq UNINDEXED, label UNINDEXED, body, tokenize='porter unicode61')")
        db.execute("INSERT INTO books(session,name,digest,parts,chars,examples) VALUES ('chat-a','Field manual','d1',3,30,0)")
        db.execute("INSERT INTO books(session,name,digest,parts,chars,examples) VALUES ('chat-b','Other','d2',1,5,0)")
        for seq in range(1, 4):
            db.execute('INSERT INTO book_text VALUES (?,?,?,?,?)', ('chat-a', 1, seq, f'Part {seq}', f'Passage number {seq}. ' + 'x' * 10))
        db.execute('INSERT INTO book_text VALUES (?,?,?,?,?)', ('chat-b', 2, 1, 'Part 1', 'Belongs to chat b'))


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name) / 'corpus'
        self.folder.mkdir()
        make_corpus(self.folder)
        self.db = str(Path(self.tmp.name) / 'assistant.db')
        make_books(self.db)

    def tearDown(self):
        self.tmp.cleanup()

    def test_every_source_is_listed_once_with_its_train_text(self):
        listed = lr.sources(self.folder)
        self.assertEqual([s['id'] for s in listed], ['short', 'water'])
        self.assertEqual(next(s for s in listed if s['id'] == 'water')['shard'], 'train/water.txt')

    def test_read_source_pages_through_the_whole_text(self):
        first = lr.read_source(self.folder, 'water', 0)
        self.assertEqual(len(first['text']), lr.PAGE_CHARS)
        self.assertEqual(first['total'], 54000)
        pieces = [first['text']]
        offset = first['next']
        while offset is not None:
            page = lr.read_source(self.folder, 'water', offset)
            pieces.append(page['text'])
            offset = page['next']
        self.assertEqual(''.join(pieces), (self.folder / 'train' / 'water.txt').read_text(encoding='utf8'))

    def test_only_listed_sources_can_be_read(self):
        with self.assertRaises(ValueError):
            lr.read_source(self.folder, '../raw/secret.txt')
        with self.assertRaises(ValueError):
            lr.read_source(self.folder, 'nothing-here')

    def test_load_source_hands_the_train_file_to_learn_for_this_session(self):
        seen = []
        def fake_learn(path, session, file, name=None, **kwargs):
            seen.append((session, Path(file).name, name))
            return 'Book 9: Fire notes'
        message = lr.load_source(self.folder, 'short', self.db, 'chat-a', fake_learn)
        self.assertEqual(message, 'Book 9: Fire notes')
        self.assertEqual(seen, [('chat-a', 'short.txt', 'Fire notes.txt')])

    def test_saved_books_are_listed_per_chat(self):
        self.assertEqual([b['name'] for b in lr.saved_books(self.db, 'chat-a')], ['Field manual'])
        self.assertEqual(lr.saved_books(self.db, 'chat-none'), [])

    def test_saved_book_reads_in_order_and_stays_in_its_chat(self):
        page = lr.read_book(self.db, 'chat-a', 1)
        self.assertEqual([p['seq'] for p in page['passages']], [1, 2, 3])
        self.assertEqual(page['passages'][0]['label'], 'Part 1')
        self.assertIsNone(page['next'])
        with self.assertRaises(ValueError):
            lr.read_book(self.db, 'chat-a', 2)  # book 2 belongs to chat-b

    def test_saved_book_pages_by_passage(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DELETE FROM book_text WHERE session='chat-a'")
            for seq in range(1, 6):
                db.execute('INSERT INTO book_text VALUES (?,?,?,?,?)', ('chat-a', 1, seq, f'P{seq}', 'y' * 9000))
        first = lr.read_book(self.db, 'chat-a', 1)
        self.assertEqual([p['seq'] for p in first['passages']], [1, 2])
        second = lr.read_book(self.db, 'chat-a', 1, after=first['next'])
        self.assertEqual([p['seq'] for p in second['passages']], [3, 4])

    def test_handle_routes_commands(self):
        out = lr.handle(self.db, dict(command='list', session='chat-a'), folder=self.folder)
        self.assertEqual(len(out['sources']), 2)
        self.assertEqual(out['books'][0]['name'], 'Field manual')
        self.assertEqual(lr.handle(self.db, dict(command='read-source', source='short'), folder=self.folder)['text'],
                         'A short text about fire.')
        with self.assertRaises(ValueError):
            lr.handle(self.db, dict(command='load-source', source='short'), folder=self.folder, learn=lambda *a, **k: '')
        with self.assertRaises(ValueError):
            lr.handle(self.db, dict(command='delete-everything'), folder=self.folder)


if __name__ == '__main__':
    unittest.main()
