"""Database ingestion: rows out of Grove's SQLite stores into ICM files."""
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
import unittest

import icm_forms
import icm_ingest
import icm_memory
import icm_quotes
import icm_write


def chat_db(path):
    db = sqlite3.connect(path)
    db.executescript("""
      CREATE TABLE notes(session TEXT,title TEXT,body TEXT,PRIMARY KEY(session,title));
      CREATE TABLE preferences(session TEXT,title TEXT,body TEXT,PRIMARY KEY(session,title));
      CREATE TABLE facts(session TEXT,question TEXT,answer TEXT,PRIMARY KEY(session,question));
      CREATE TABLE work(id INTEGER PRIMARY KEY,session TEXT,body TEXT,due TEXT,done INTEGER DEFAULT 0);
      CREATE TABLE turns(id INTEGER PRIMARY KEY, session TEXT, question TEXT, answer TEXT);
    """)
    db.executemany('INSERT INTO notes VALUES(?,?,?)',
                   [('dana', 'Acme renewal', 'Renewal runs to 2027-06-30, contact is Priya.'),
                    ('dana', 'Studio move', 'Moving the studio to Casper in March.'),
                    ('other', 'Not mine', 'Another workspace row.')])
    db.execute('INSERT INTO preferences VALUES(?,?,?)', ('dana', 'Tone', 'Plain English, no em dashes.'))
    db.execute('INSERT INTO facts VALUES(?,?,?)', ('dana', 'what is the renewal date', '2027-06-30'))
    db.execute('INSERT INTO work VALUES(?,?,?,?,?)', (1, 'dana', 'Send the renewal summary', '2027-01-10', 0))
    db.execute('INSERT INTO work VALUES(?,?,?,?,?)', (2, 'dana', 'Old done item', '', 1))
    db.execute('INSERT INTO turns VALUES(?,?,?,?)', (1, 'dana', 'when is the renewal?', 'June 2027.'))
    db.commit()
    db.close()


def packs_db(path):
    db = sqlite3.connect(path)
    db.executescript("""
      CREATE TABLE packs(name TEXT PRIMARY KEY,title,source,license,version,sha256,rows);
      CREATE TABLE facts(pack,subject,relation,value,ref,s,r,v);
    """)
    db.execute('INSERT INTO packs VALUES(?,?,?,?,?,?,?)',
               ('periodic', 'Periodic table', 'OpenStax', 'CC-BY-4.0', '1.0', 'x', 2))
    db.executemany('INSERT INTO facts VALUES(?,?,?,?,?,?,?,?)',
                   [('periodic', 'Helium', 'symbol', 'He', 'row 2', '', '', ''),
                    ('periodic', 'Helium', 'atomic number', '2', 'row 2', '', '', '')])
    db.commit()
    db.close()


def docs_db(path):
    db = sqlite3.connect(path)
    db.execute('CREATE VIRTUAL TABLE docs USING fts5(source UNINDEXED, body)')
    db.execute("INSERT INTO docs VALUES('notes/lease.md','The lease ends 2027-09-30 and renews automatically.')")
    db.commit()
    db.close()


class Ingest(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.chat = self.root / 'assistant.db'
        self.packs = self.root / 'packs.db'
        self.docs = self.root / 'knowledge.db'
        chat_db(self.chat)
        packs_db(self.packs)
        docs_db(self.docs)
        self.paths = {'chat': str(self.chat), 'packs': str(self.packs),
                      'documents': str(self.docs), 'library': None}
        self.memory = icm_memory.init(self.root / 'icm', 'dana')

    def test_available_reports_what_each_store_holds(self):
        counts = icm_ingest.available(self.paths)
        self.assertEqual(counts['notes'], 3)
        self.assertEqual(counts['preferences'], 1)
        self.assertEqual(counts['facts'], 1)
        self.assertEqual(counts['work'], 2)
        self.assertEqual(counts['packs'], 2)
        self.assertEqual(counts['documents'], 1)
        self.assertEqual(icm_ingest.available({'chat': None}), {})

    def test_missing_databases_are_ignored_not_created(self):
        paths = {'chat': str(self.root / 'nope.db'), 'packs': str(self.root / 'nope2.db'),
                 'documents': None, 'library': None}
        self.assertEqual(icm_ingest.available(paths), {})
        report = icm_ingest.apply(paths, 'dana', workspace=self.memory)
        self.assertEqual(report['totals']['written'], 0)
        self.assertFalse((self.root / 'nope.db').exists())

    def test_memory_import_writes_cited_leaves_and_only_this_session(self):
        report = icm_ingest.apply(self.paths, 'dana', workspace=self.memory)
        self.assertEqual(report['form'], 'memory')
        notes = (self.memory / 'topics/notes.md').read_text()
        self.assertIn('Acme renewal', notes)
        self.assertIn('[source: assistant.db#notes/Acme renewal]', notes)
        self.assertNotIn('Not mine', notes)
        self.assertIn('Open work (2027-01-10)', (self.memory / 'topics/work.md').read_text())
        self.assertNotIn('Old done item', (self.memory / 'topics/work.md').read_text())
        self.assertTrue((self.memory / 'events/timeline.md').is_file())
        again = icm_ingest.apply(self.paths, 'dana', workspace=self.memory)
        self.assertEqual(again['totals']['written'], 0)
        self.assertEqual(again['totals']['updated'], 0)

    def test_import_into_a_record_library_builds_cards(self):
        built = icm_forms.build_form(self.root / 'ws', 'clients', 'library')
        root = Path(built['path'])
        report = icm_ingest.apply(self.paths, 'dana', workspace=root)
        self.assertEqual(report['form'], 'library')
        card = (root / 'records/acme-renewal.md').read_text()
        self.assertIn('type: record', card)
        self.assertIn('## Where it stands', card)
        self.assertIn('## What it holds', card)
        self.assertIn('imported from', card)
        self.assertTrue(icm_forms.check_form(root, 'library')['ok'],
                        icm_forms.check_form(root, 'library')['problems'])

    def test_import_into_a_bundle_produces_quotable_sources(self):
        built = icm_forms.build_form(self.root / 'ws', 'research', 'bundle')
        root = Path(built['path'])
        report = icm_ingest.apply(self.paths, 'dana', workspace=root)
        self.assertEqual(report['form'], 'bundle')
        raw = (root / 'sources/raw/periodic.md').read_text()
        self.assertIn('- Helium — symbol: He', raw)
        concept = (root / 'concepts/helium.md').read_text()
        self.assertIn('## In their words', concept)
        self.assertIn('"He" (periodic)', concept)
        quotes = icm_quotes.check(root)
        self.assertTrue(quotes['ok'], quotes['problems'])
        self.assertGreaterEqual(quotes['quotes'], 1)
        self.assertTrue((root / 'sources/raw/lease.md').is_file())
        self.assertTrue((root / 'sources/lease.md').is_file())

    def test_pipeline_imports_into_input_and_other_forms_are_refused(self):
        pipeline = icm_forms.build_form(self.root / 'ws', 'run', 'pipeline', stages=['draft'])
        report = icm_ingest.apply(self.paths, 'dana', workspace=pipeline['path'])
        self.assertEqual(report['form'], 'pipeline')
        self.assertTrue((Path(pipeline['path']) / 'input/notes-assistant.md').is_file())
        context_map = icm_forms.build_form(self.root / 'ws', 'teams', 'context-map')
        with self.assertRaises(ValueError):
            icm_ingest.apply(self.paths, 'dana', workspace=context_map['path'])

    def test_dry_run_plans_without_writing(self):
        built = icm_forms.build_form(self.root / 'ws', 'dry', 'library')
        root = Path(built['path'])
        before = sorted(p.relative_to(root).as_posix() for p in root.rglob('*.md'))
        report = icm_ingest.apply(self.paths, 'dana', workspace=root, dry_run=True)
        self.assertTrue(report['dry_run'])
        self.assertGreater(report['planned'], 0)
        self.assertEqual(before, sorted(p.relative_to(root).as_posix() for p in root.rglob('*.md')))

    def test_source_selection_is_honoured(self):
        report = icm_ingest.apply(self.paths, 'dana', sources=['notes'], workspace=self.memory)
        self.assertEqual(report['sources'], {'notes': 2})
        self.assertEqual(report['totals']['written'], 1)
        self.assertFalse((self.memory / 'topics/work.md').exists())

    def test_imported_cards_pass_the_write_gate_and_verify(self):
        built = icm_forms.build_form(self.root / 'ws', 'gate', 'library')
        root = Path(built['path'])
        icm_ingest.apply(self.paths, 'dana', workspace=root)
        report = icm_write.verify(root)
        self.assertEqual(report['stale'], 0, report)
        self.assertGreaterEqual(report['verified'] + report['active'] + report['stub'], 3)

    def test_summary_and_paths_from_are_small_and_stable(self):
        paths = icm_ingest.paths_from({'packs_db': 'p.db', 'index': 'k.db'}, '/tmp/a.db')
        self.assertEqual(paths['chat'], '/tmp/a.db')
        self.assertEqual(paths['packs'], 'p.db')
        self.assertEqual(paths['documents'], 'k.db')
        report = icm_ingest.apply(self.paths, 'dana', workspace=self.memory)
        line = icm_ingest.summary(report)
        self.assertIn('Imported into', line)
        self.assertIn('Rows read: notes 2', line)
        self.assertIn('Nothing written yet', icm_ingest.summary(
            icm_ingest.apply(self.paths, 'dana', workspace=self.memory, dry_run=True)))


if __name__ == '__main__':
    unittest.main()
