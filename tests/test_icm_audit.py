"""Regressions from the deep ICM audit: each test pins one bug that was found.

The gate, the memory tidy, the import and the core file verbs all had paths
where a note could verify without evidence, a digest could be lost, a raw
source could be rewritten, or a file could be written outside its folder.
"""
import os
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import dashboard_icm
import icm_core
import icm_ingest
import icm_memory
import icm_quotes
import icm_workspace
import icm_write


def raw_workspace(root, files=None):
    (root / 'sources' / 'raw').mkdir(parents=True, exist_ok=True)
    for name in ('_meta', '_tools', 'concepts', 'records', 'topics'):
        (root / name).mkdir(parents=True, exist_ok=True)
    for name, text in (files or {'acme.md': 'Acme signed the renewal on 2027-06-30 in Casper.\n'}).items():
        (root / 'sources' / 'raw' / name).write_text(text, encoding='utf-8')
    return root


def claim(body, status='verified'):
    return f'---\ntype: claim\ndescription: a claim\nstatus: {status}\n---\n\n{body}\n'


class GateEvidence(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = raw_workspace(Path(self.folder.name))
        (self.root / 'topics' / 'stub.md').write_text('---\ntype: note\nstatus: stub\n---\n\n- A model claim.\n')

    def test_placeholders_urls_rows_and_self_notes_never_verify(self):
        for cite in ('[source: <path>]', '[source: https://example.com/x]',
                     '[source: assistant.db#notes/nope]', '[[topics/stub.md]]', '[source: topics/stub.md]'):
            with self.subTest(cite=cite):
                verdict = icm_write.audit(self.root, 'concepts/c.md',
                                          claim(f'Acme renewal is 2029-01-01 {cite}'))
                self.assertEqual(verdict['status'], 'stub')
                self.assertTrue(verdict['problems'])

    def test_a_checked_quote_verifies_and_a_citation_alone_does_not(self):
        quoted = claim('"Acme signed the renewal on 2027-06-30" (acme) [source: sources/raw/acme.md]')
        self.assertEqual(icm_write.audit(self.root, 'concepts/c.md', quoted)['status'], 'verified')
        cited_only = claim('Acme signed the renewal on 2027-06-30 [source: sources/raw/acme.md]')
        self.assertEqual(icm_write.audit(self.root, 'concepts/c.md', cited_only)['status'], 'stub')

    def test_quotes_match_whole_words_only(self):
        (self.root / 'sources' / 'raw' / 'soil.md').write_text('The soil was dry in August.\n')
        verdict = icm_write.audit(self.root, 'concepts/q.md', claim('"oil was dry" (soil)'))
        self.assertEqual(verdict['status'], 'stub')
        self.assertTrue(any('not found' in problem for problem in verdict['problems']))
        self.assertEqual(icm_quotes._match_in_order(['was dry'], 'the soil was dry')[0], None)

    def test_a_cut_quote_must_not_drop_a_negation(self):
        (self.root / 'sources' / 'raw' / 'neg.md').write_text('We will pay the fee but not the penalty.\n')
        verdict = icm_write.audit(self.root, 'concepts/n.md',
                                  claim('"We will pay the fee ... the penalty" (neg)'))
        self.assertEqual(verdict['status'], 'stub')

    def test_a_verified_note_needs_a_checked_quote_on_every_claim(self):
        body = '"Acme signed the renewal on 2027-06-30" (acme)\n- The fee is a surprise.\n'
        verdict = icm_write.audit(self.root, 'concepts/c.md', claim(body))
        self.assertEqual(verdict['status'], 'stub')
        self.assertTrue(any('no quote checked' in problem for problem in verdict['problems']))

    def test_edit_and_append_never_leave_verified_over_a_bad_quote(self):
        good = claim('"Acme signed the renewal on 2027-06-30" (acme)')
        self.assertEqual(icm_write.write(self.root, 'concepts/c.md', good)['status'], 'verified')
        edited = icm_write.edit(self.root, 'concepts/c.md', '2027-06-30', '2029-01-01')
        self.assertEqual(edited['status'], 'stub')
        self.assertIn('status: stub', (self.root / 'concepts/c.md').read_text())
        icm_write.write(self.root, 'concepts/c.md', good)
        appended = icm_write.append(self.root, 'concepts/c.md', ['"Acme pays one million dollars" (acme)'])
        self.assertEqual(appended['status'], 'stub')
        text = (self.root / 'concepts/c.md').read_text()
        self.assertIn('status: stub', text)
        self.assertNotIn('status: verified', text)

    def test_the_writer_caps_the_number_of_write_attempts(self):
        writer = icm_write.Writer(self.root)
        writer.dispatch('memory_write', {'path': 'concepts/a.md', 'content': claim('x', 'stub')})
        for index in range(icm_write.MAX_WRITES + 2):
            last = writer.dispatch('memory_append', {'path': 'concepts/a.md', 'lines': [f'- line {index}']})
        self.assertIn('Write limit reached', last)


class CoreFiles(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)

    def test_inline_yaml_comments_are_not_part_of_the_value(self):
        meta, _ = icm_core.frontmatter('---\ntype: note\nstatus: verified # checked by hand\n---\n\nbody\n')
        self.assertEqual(meta['status'], 'verified')
        meta, _ = icm_core.frontmatter('---\ndescription: "Issue #5 is open"\n---\n')
        self.assertEqual(meta['description'], 'Issue #5 is open')

    def test_writing_onto_a_directory_is_an_answer_not_a_crash(self):
        (self.root / 'topics' / 'dir.md').mkdir(parents=True)
        result = icm_core.Workspace(self.root).write_file('topics/dir.md', 'x')
        self.assertTrue(result.startswith('Error:'), result)
        verdict = icm_write.write(self.root, 'topics/dir.md', claim('x', 'stub'))
        self.assertFalse(verdict['ok'])

    def test_grep_and_listing_never_follow_a_symlink_out_of_the_workspace(self):
        with TemporaryDirectory() as outside:
            secret = Path(outside) / 'secret.txt'
            secret.write_text('TOPSECRET\n')
            (self.root / 'topics').mkdir()
            os.symlink(secret, self.root / 'topics' / 'link.md')
            self.assertIn('No matches', icm_core.Workspace(self.root).grep('TOPSECRET'))
            self.assertNotIn('link.md', [rel for rel, _ in icm_core._iter_files(self.root)])

    def test_archive_works_in_a_folder_without_stages(self):
        (self.root / 'input').mkdir()
        (self.root / 'input' / 'a.md').write_text('x')
        result = icm_workspace.archive(self.root, when='2027-01-02')
        self.assertEqual(result['moved'], ['_archive/2027-01-02/a.md'])


class MemoryTidy(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.base = Path(self.folder.name) / 'mem'
        icm_memory.init(self.base, 'dana')
        self.root = icm_memory.session_root(self.base, 'dana')

    def test_an_oversized_digest_is_kept_when_its_archive_copy_fails(self):
        (self.root / 'sessions').mkdir(exist_ok=True)
        digest = self.root / 'sessions' / '2020-01-01.md'
        digest.write_text('- big line\n' * 7000)
        result = icm_memory.consolidate(self.base, 'dana', keep_days=30, when=1798761600)
        self.assertTrue(digest.exists(), 'the digest was deleted without being archived')
        self.assertEqual(result['archived'], [])
        self.assertTrue(result['skipped'])

    def test_tidy_never_rewrites_verbatim_sources(self):
        (self.root / 'sources' / 'raw').mkdir(parents=True, exist_ok=True)
        raw = self.root / 'sources' / 'raw' / 'chat.md'
        raw.write_text('# chat\n\n- Turn 1: same\n- Turn 1: same\n')
        result = icm_memory.consolidate(self.base, 'dana', keep_days=30, when=1798761600)
        self.assertNotIn('sources/raw/chat.md', result['leaves_changed'])
        self.assertEqual(raw.read_text(), '# chat\n\n- Turn 1: same\n- Turn 1: same\n')

    def test_an_empty_name_never_points_at_the_workspace_folder(self):
        folder = icm_memory.workspace_base(self.base)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'clients').mkdir()
        text = icm_memory.command(self.base, 'dana', '/icm verify !!!')[1]
        self.assertIn('No workspace named', text)
        self.assertFalse((folder / 'input').exists())


class Import(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.tmp = Path(self.folder.name)
        self.db = self.tmp / 'chat.db'
        con = sqlite3.connect(self.db)
        con.executescript(
            "CREATE TABLE notes(session,title,body,PRIMARY KEY(session,title));"
            "CREATE TABLE preferences(session,title,body,PRIMARY KEY(session,title));"
            "CREATE TABLE facts(session,question,answer,PRIMARY KEY(session,question));"
            "CREATE TABLE work(id INTEGER PRIMARY KEY,session,body,due,done);"
            "CREATE TABLE turns(id INTEGER PRIMARY KEY,session,question,answer);")
        con.commit()
        con.close()

    def execute(self, sql, params=()):
        con = sqlite3.connect(self.db)
        con.execute(sql, params)
        con.commit()
        con.close()

    def test_an_empty_source_list_imports_nothing(self):
        self.execute("INSERT INTO notes VALUES('dana','T','hello')")
        paths = icm_ingest.paths_from({}, str(self.db))
        report = icm_ingest.apply(paths, 'dana', sources=[], workspace=self.tmp, form='pipeline', dry_run=True)
        self.assertEqual(report['planned'], 0)
        self.assertEqual(report['sources'], {})

    def test_index_switched_off_is_not_replaced_by_a_cwd_file(self):
        self.assertIsNone(icm_ingest.paths_from({'index': False})['documents'])

    def test_a_large_document_is_cut_and_its_card_points_at_a_real_raw_copy(self):
        kdb = self.tmp / 'knowledge.db'
        con = sqlite3.connect(kdb)
        con.execute('CREATE VIRTUAL TABLE docs USING fts5(source UNINDEXED, body)')
        con.execute('INSERT INTO docs VALUES(?,?)', ('big.md', 'word ' * 14000))
        con.commit()
        con.close()
        bundle = self.tmp / 'bundle'
        (bundle / '_meta').mkdir(parents=True)
        (bundle / 'sources').mkdir()
        (bundle / 'concepts').mkdir()
        report = icm_ingest.apply(icm_ingest.paths_from({'index': str(kdb)}), 'dana',
                                  sources=['documents'], workspace=bundle, form='bundle')
        self.assertEqual(report['skipped'], [])
        raw = (bundle / 'sources/raw/big.md').read_text()
        self.assertIn('cut at', raw)
        self.assertLessEqual(len(raw.encode('utf-8')), icm_ingest.MAX_IMPORT_CHARS)
        self.assertIn('sources/raw/big.md', (bundle / 'sources/big.md').read_text())

    def test_an_edited_row_replaces_its_line(self):
        self.execute("INSERT INTO notes VALUES('dana','Renewal','runs to 2027-06-30')")
        paths = icm_ingest.paths_from({}, str(self.db))
        workspace = icm_memory.session_root(self.tmp / 'mem', 'dana')
        icm_memory.init(self.tmp / 'mem', 'dana')
        icm_ingest.apply(paths, 'dana', sources=['notes'], workspace=workspace)
        self.execute("UPDATE notes SET body='runs to 2028-06-30' WHERE title='Renewal'")
        second = icm_ingest.apply(paths, 'dana', sources=['notes'], workspace=workspace)
        text = (workspace / 'topics/notes.md').read_text()
        self.assertEqual(second['totals']['updated'], 1)
        self.assertIn('2028-06-30', text)
        self.assertNotIn('2027-06-30', text)

    def test_rows_with_colliding_titles_settle_after_one_run(self):
        self.execute("INSERT INTO work VALUES(1,'dana','Call Ann','2027-01-10',0)")
        self.execute("INSERT INTO work VALUES(2,'dana','Call Ann!','2027-01-11',0)")
        paths = icm_ingest.paths_from({}, str(self.db))
        library = self.tmp / 'lib'
        (library / 'records').mkdir(parents=True)
        (library / '_meta').mkdir()
        icm_ingest.apply(paths, 'dana', sources=['work'], workspace=library, form='library')
        again = icm_ingest.apply(paths, 'dana', sources=['work'], workspace=library, form='library')
        self.assertEqual(again['totals']['updated'], 0)
        self.assertEqual(again['totals']['unchanged'], 2)

    def test_a_pack_with_an_underscore_name_quotes_its_own_raw_file(self):
        pdb = self.tmp / 'packs.db'
        con = sqlite3.connect(pdb)
        con.executescript(
            "CREATE TABLE packs(name TEXT PRIMARY KEY,title,source,license,version,sha256,rows);"
            "CREATE TABLE facts(pack,subject,relation,value,ref,s,r,v);")
        con.execute("INSERT INTO packs VALUES('open_stax','Open Stax','src','CC','1','x',1)")
        con.execute("INSERT INTO facts VALUES('open_stax','Helium','symbol','He','row 2','','','')")
        con.commit()
        con.close()
        bundle = self.tmp / 'bundle'
        (bundle / '_meta').mkdir(parents=True)
        (bundle / 'sources').mkdir()
        (bundle / 'concepts').mkdir()
        icm_ingest.apply(icm_ingest.paths_from({'packs_db': str(pdb)}), 'dana', sources=['packs'],
                         workspace=bundle, form='bundle')
        concept = (bundle / 'concepts/helium.md').read_text()
        self.assertIn('`sources/raw/open-stax.md`', concept)
        self.assertIn('open-stax', icm_quotes.load_sources(bundle)[0])


class DashboardEdges(unittest.TestCase):
    def test_an_empty_source_list_is_refused_by_the_dashboard(self):
        with TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                dashboard_icm.handle_icm({'action': 'icmIngest', 'sources': []},
                                         {'icm_root': tmp}, 'dana')


    def test_imported_files_cite_the_database_name_not_its_directory(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = root / 'private' / 'assistant.db'
            db.parent.mkdir()
            con = sqlite3.connect(db)
            con.executescript("CREATE TABLE notes(session TEXT,title TEXT,body TEXT,PRIMARY KEY(session,title));"
                              "CREATE TABLE preferences(session TEXT,title TEXT,body TEXT,PRIMARY KEY(session,title));"
                              "CREATE TABLE facts(session TEXT,question TEXT,answer TEXT,PRIMARY KEY(session,question));"
                              "CREATE TABLE work(id INTEGER PRIMARY KEY,session TEXT,body TEXT,due TEXT,done INTEGER DEFAULT 0);"
                              "CREATE TABLE turns(id INTEGER PRIMARY KEY,session TEXT,question TEXT,answer TEXT);")
            con.execute("INSERT INTO notes VALUES('dana','Acme renewal','Renewal runs to 2027-06-30.')")
            con.commit(); con.close()
            bundle = root / 'bundle'
            for name in ('_meta', 'sources', 'concepts'):
                (bundle / name).mkdir(parents=True)
            paths = icm_ingest.paths_from({}, str(db))
            icm_ingest.apply(paths, 'dana', sources=['notes'], workspace=bundle, form='bundle')
            written = [f for f in bundle.rglob('*') if f.is_file()]
            self.assertTrue(written)
            for file in written:
                self.assertNotIn(str(root), file.read_text(encoding='utf-8'), file.name)
            self.assertIn('source: assistant.db#notes\n',
                          (bundle / 'sources/raw/notes-assistant.md').read_text(encoding='utf-8'))


class NothingSilentlyCut(unittest.TestCase):
    """Every cut the importer makes is named in its report."""

    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)

    def chat(self, notes):
        db = self.root / 'assistant.db'
        con = sqlite3.connect(db)
        con.executescript("CREATE TABLE notes(session TEXT,title TEXT,body TEXT,PRIMARY KEY(session,title));"
                          "CREATE TABLE preferences(session TEXT,title TEXT,body TEXT,PRIMARY KEY(session,title));"
                          "CREATE TABLE facts(session TEXT,question TEXT,answer TEXT,PRIMARY KEY(session,question));"
                          "CREATE TABLE work(id INTEGER PRIMARY KEY,session TEXT,body TEXT,due TEXT,done INTEGER DEFAULT 0);"
                          "CREATE TABLE turns(id INTEGER PRIMARY KEY,session TEXT,question TEXT,answer TEXT);")
        con.executemany('INSERT INTO notes VALUES(?,?,?)',
                        [('dana', f'Note {i:03d}', f'Body {i}.') for i in range(notes)])
        con.commit(); con.close()
        return icm_ingest.paths_from({}, str(db))

    def test_notes_over_the_row_limit_are_reported_as_cut(self):
        paths = self.chat(icm_ingest.MAX_ROWS + 5)
        bundle = self.root / 'bundle'
        for name in ('_meta', 'sources', 'concepts'):
            (bundle / name).mkdir(parents=True)
        plan = icm_ingest.plan(paths, 'dana', sources=['notes'], workspace=bundle, form='bundle')
        self.assertEqual(plan['counts']['notes'], icm_ingest.MAX_ROWS)
        self.assertEqual(plan['clipped'], ['notes'])
        report = icm_ingest.apply(paths, 'dana', sources=['notes'], workspace=bundle, form='bundle', dry_run=True)
        self.assertIn('Cut at the import limit for notes', icm_ingest.summary(report))

    def test_a_small_import_reports_no_cut(self):
        paths = self.chat(3)
        bundle = self.root / 'bundle'
        for name in ('_meta', 'sources', 'concepts'):
            (bundle / name).mkdir(parents=True)
        report = icm_ingest.apply(paths, 'dana', sources=['notes'], workspace=bundle, form='bundle')
        self.assertEqual(report['clipped'], [])
        self.assertNotIn('Cut', icm_ingest.summary(report))

    def test_every_pack_is_represented_and_sampled_facts_are_reported(self):
        db = self.root / 'packs.db'
        con = sqlite3.connect(db)
        con.executescript("CREATE TABLE packs(name TEXT PRIMARY KEY,title,source,license,version,sha256,rows);"
                          "CREATE TABLE facts(pack,subject,relation,value,ref,s,r,v);")
        for pack in ('alpha', 'beta', 'gamma', 'zeta'):
            con.execute('INSERT INTO packs VALUES(?,?,?,?,?,?,?)', (pack, pack.title(), 'src', 'MIT', '08-x', 'h', 40))
            for i in range(40):
                con.execute('INSERT INTO facts VALUES(?,?,?,?,?,?,?,?)',
                            (pack, f'subject {i:02d}', 'is', f'value {i}', '', '', '', ''))
        con.commit(); con.close()
        paths = icm_ingest.paths_from({}, None)
        paths['packs'] = str(db)
        bundle = self.root / 'bundle'
        for name in ('_meta', 'sources', 'concepts'):
            (bundle / name).mkdir(parents=True)
        plan = icm_ingest.plan(paths, 'dana', sources=['packs'], workspace=bundle, form='bundle')
        self.assertEqual(plan['counts']['packs'], 4)
        self.assertIn('packs', plan['clipped'])
        # The last pack alphabetically is reached too: the sample is per pack, not a global prefix.
        raw = [entry for entry in plan['entries'] if entry['path'].startswith('sources/raw/')]
        self.assertTrue(any('zeta' in entry['path'] for entry in raw), [e['path'] for e in raw])


class StableReimport(unittest.TestCase):
    """Re-importing unchanged rows is a no-op, and a cut quote still checks out."""

    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.db = self.root / 'packs.db'
        con = sqlite3.connect(self.db)
        con.executescript("CREATE TABLE packs(name TEXT PRIMARY KEY,title,source,license,version,sha256,rows);"
                          "CREATE TABLE facts(pack,subject,relation,value,ref,s,r,v);")
        con.execute('INSERT INTO packs VALUES(?,?,?,?,?,?,?)', ('wiki', 'Climate', 'src', 'CC0', '08-x', 'h', 1))
        long_value = ('The 100,000-year problem refers to a discrepancy between the reconstructed temperature '
                      'record and the reconstructed insolation over the past 800,000 years. ' * 3)
        con.execute('INSERT INTO facts VALUES(?,?,?,?,?,?,?,?)', ('wiki', 'Orbit', 'summary', long_value, '', '', '', ''))
        con.commit(); con.close()
        self.paths = icm_ingest.paths_from({}, None)
        self.paths['packs'] = str(self.db)
        self.bundle = self.root / 'bundle'
        for name in ('_meta', 'sources', 'concepts'):
            (self.bundle / name).mkdir(parents=True)

    def test_a_second_import_of_the_same_rows_writes_nothing(self):
        first = icm_ingest.apply(self.paths, 'dana', sources=['packs'], workspace=self.bundle, form='bundle',
                                 when=1798761600)
        self.assertTrue(first['written'])
        again = icm_ingest.apply(self.paths, 'dana', sources=['packs'], workspace=self.bundle, form='bundle',
                                 when=1798863000)
        self.assertEqual(again['updated'], [])
        self.assertEqual(again['written'], [])
        self.assertEqual(again['unchanged'], len(first['written']))
        card = (self.bundle / 'concepts' / 'orbit.md').read_text(encoding='utf-8')
        self.assertIn('imported: 2027-01-01T00:00:00Z', card)

    def test_a_changed_row_still_updates_its_file(self):
        icm_ingest.apply(self.paths, 'dana', sources=['packs'], workspace=self.bundle, form='bundle',
                         when=1798761600)
        con = sqlite3.connect(self.db)
        con.execute("UPDATE facts SET value='A different value that is not in the old card.'")
        con.commit(); con.close()
        again = icm_ingest.apply(self.paths, 'dana', sources=['packs'], workspace=self.bundle, form='bundle',
                                 when=1798863000)
        self.assertTrue(again['updated'], again)

    def test_an_imported_bundle_verifies_clean(self):
        icm_ingest.apply(self.paths, 'dana', sources=['packs'], workspace=self.bundle, form='bundle',
                         when=1798761600)
        result = icm_write.verify(self.bundle)
        self.assertTrue(result['ok'], result['problems'])
        self.assertEqual(result['stale'], 0)

    def test_a_cut_quote_ends_on_a_word_and_checks_out(self):
        icm_ingest.apply(self.paths, 'dana', sources=['packs'], workspace=self.bundle, form='bundle',
                         when=1798761600)
        card = (self.bundle / 'concepts' / 'orbit.md').read_text(encoding='utf-8')
        quote = [line for line in card.splitlines() if line.startswith('- "')][0]
        self.assertTrue(quote.endswith('" (wiki)'), quote)
        self.assertIn(' ..." (wiki)', quote)
        self.assertIn('status: active', card)
        # The cut quote, cited from a verified note, passes the same gate a model's note would.
        note = ('---\ntype: claim\ndescription: orbit\nstatus: verified\n---\n\n'
                + quote.replace('- ', '', 1) + '\n')
        verdict = icm_write.audit(self.bundle, 'concepts/orbit-claim.md', note)
        self.assertEqual(verdict['status'], 'verified', verdict)


class VerifyReadsEverything(unittest.TestCase):
    def test_verify_does_not_say_ok_over_notes_it_did_not_read(self):
        from unittest.mock import patch
        with TemporaryDirectory() as tmp:
            root = raw_workspace(Path(tmp))
            for i in range(5):
                (root / 'concepts' / f'n{i}.md').write_text(
                    '---\ntype: concept\ndescription: n\nstatus: active\n---\n\nA prose line.\n', encoding='utf-8')
            with patch('icm_write.MAX_NOTES', 3):
                result = icm_write.verify(root)
            self.assertFalse(result['ok'])
            self.assertTrue(any('only the first 3 were checked' in p for p in result['problems']), result['problems'])
            self.assertEqual(icm_write.verify(root)['ok'], True)


class OversizedSources(unittest.TestCase):
    def test_a_source_too_large_to_read_is_reported_not_skipped_silently(self):
        import icm_quotes
        with TemporaryDirectory() as tmp:
            root = raw_workspace(Path(tmp), {'big.md': 'x' * (icm_quotes.MAX_SOURCE_BYTES + 10)})
            _sources, problems = icm_quotes.load_sources(root)
            self.assertTrue(any('big.md' in p and 'cannot be checked' in p for p in problems), problems)


if __name__ == '__main__':
    unittest.main()
