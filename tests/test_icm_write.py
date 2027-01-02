"""Model-authored memory: the fact gate, the write verbs and the walk side."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import icm_core
import icm_memory
import icm_write


def note(status='verified', body='# A\n\n- "Renewal runs to 2027-06-30" (notes) [source: sources/raw/notes.md]\n', kind='concept'):
    return f'---\ntype: {kind}\ndescription: a note\nstatus: {status}\n---\n\n{body}'


class WriteGate(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        for folder in ('sources/raw', '_meta', '_tools', 'concepts', 'records'):
            (self.root / folder).mkdir(parents=True, exist_ok=True)
        (self.root / 'sources/raw/notes.md').write_text('Renewal runs to 2027-06-30.\n')
        (self.root / 'notes.md').write_text('Renewal runs to 2027-06-30.\n')

    def test_verified_note_needs_a_citation_and_keeps_its_quote(self):
        result = icm_write.write(self.root, 'concepts/renewal.md', note())
        self.assertTrue(result['ok'], result)
        self.assertEqual(result['status'], 'verified')
        self.assertEqual(result['citations'], 2)  # one quote, one path citation
        self.assertIn('status: verified', (self.root / 'concepts/renewal.md').read_text())

    def test_a_claim_without_evidence_is_stored_as_a_stub(self):
        result = icm_write.write(self.root, 'concepts/bare.md', note(body='# A\n\n- The renewal is the biggest deal.\n'))
        self.assertTrue(result['ok'])
        self.assertEqual(result['status'], 'stub')
        self.assertTrue(any('verified' in problem for problem in result['problems']))
        self.assertIn('status: stub', (self.root / 'concepts/bare.md').read_text())

    def test_a_quote_that_is_not_in_the_source_demotes_the_note(self):
        body = '# A\n\n- "Renewal runs to 2027-09-30" (notes)\n'
        result = icm_write.write(self.root, 'concepts/wrong.md', note(body=body))
        self.assertEqual(result['status'], 'stub')
        self.assertTrue(any('not found' in problem for problem in result['problems']))
        self.assertIn('status: stub', (self.root / 'concepts/wrong.md').read_text())

    def test_keep_out_phrases_and_protected_folders_are_refused(self):
        (self.root / '_meta/keep-out.txt').write_text('Project Nightjar\n')
        refused = icm_write.write(self.root, 'concepts/leak.md',
                                  note(body='# A\n\n- Project Nightjar ships in May [source: sources/raw/notes.md]\n'))
        self.assertFalse(refused['ok'])
        self.assertFalse((self.root / 'concepts/leak.md').exists())
        self.assertIn('keep-out', refused['message'])
        for path in ('_meta/schema.md', 'sources/raw/notes.md', 'AGENTS.md', '../escape.md', 'notes.txt'):
            blocked = icm_write.write(self.root, path, note())
            self.assertFalse(blocked['ok'], path)
        self.assertEqual(sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob('*.md')),
                         ['notes.md', 'sources/raw/notes.md'])

    def test_frontmatter_type_and_status_are_required_and_bounded(self):
        self.assertFalse(icm_write.write(self.root, 'concepts/x.md', '# no frontmatter\n')['ok'])
        self.assertFalse(icm_write.write(self.root, 'concepts/x.md',
                                         '---\ntype: invoice\nstatus: verified\n---\n\n# x\n')['ok'])
        self.assertFalse(icm_write.write(self.root, 'concepts/x.md',
                                         '---\ntype: concept\nstatus: finished\n---\n\n# x\n')['ok'])
        too_big = note(body='# A\n\n' + ('- filler line\n' * 3000))
        self.assertFalse(icm_write.write(self.root, 'concepts/big.md', too_big)['ok'])

    def test_append_skips_duplicates_and_edit_needs_one_occurrence(self):
        icm_write.write(self.root, 'concepts/renewal.md', note())
        first = icm_write.append(self.root, 'concepts/renewal.md',
                                 ['- Contact is Priya [source: sources/raw/notes.md]'])
        self.assertEqual(first['added'], 1)
        again = icm_write.append(self.root, 'concepts/renewal.md',
                                 ['- Contact is Priya [source: sources/raw/notes.md]'])
        self.assertEqual(again['added'], 0)
        self.assertEqual(again['status'], 'unchanged')
        missing = icm_write.edit(self.root, 'concepts/renewal.md', 'not there', 'x')
        self.assertFalse(missing['ok'])
        edited = icm_write.edit(self.root, 'concepts/renewal.md', 'Contact is Priya', 'Contact is Priya K.')
        self.assertTrue(edited['ok'], edited)

    def test_verify_demotes_notes_when_the_source_moves(self):
        quoted = note(body='# A\n\n- "Renewal runs to 2027-06-30" (notes)\n')
        icm_write.write(self.root, 'concepts/renewal.md', quoted)
        clean = icm_write.verify(self.root)
        self.assertEqual((clean['notes'], clean['verified'], clean['stale']), (1, 1, 0))
        (self.root / 'sources/raw/notes.md').write_text('The lease runs to 2027-06-30.\n')
        demoted = icm_write.verify(self.root)
        self.assertEqual(demoted['stale'], 1)
        self.assertEqual(demoted['demoted'][0]['path'], 'concepts/renewal.md')
        self.assertIn('not found', demoted['demoted'][0]['reason'])
        self.assertIn('status: stale', (self.root / 'concepts/renewal.md').read_text())
        again = icm_write.verify(self.root)
        self.assertEqual(again['stale'], 1)  # reported, not re-rewritten

    def test_database_citations_are_provenance_not_evidence(self):
        # A row the gate cannot open is not a missing path, but it does not verify.
        body = '# A\n\n- Renewal runs to 2027-06-30 [source: assistant.db#notes/acme]\n'
        result = icm_write.write(self.root, 'records/acme.md', note(kind='record', body=body))
        self.assertTrue(result['ok'], result)
        self.assertEqual(result['status'], 'stub')
        self.assertFalse(any('does not exist' in problem for problem in result['problems']))
        both = ('# A\n\n- "Renewal runs to 2027-06-30" (notes) [source: assistant.db#notes/acme]'
                ' [source: sources/raw/notes.md]\n')
        self.assertEqual(icm_write.write(self.root, 'records/acme.md', note(kind='record', body=both))['status'],
                         'verified')

    def test_placeholder_url_and_self_citations_are_not_evidence(self):
        (self.root / 'concepts/stub.md').write_text('---\ntype: note\nstatus: stub\n---\n\n- A model claim.\n')
        cases = {
            'placeholder': '[source: <path>]',
            'url': '[source: https://example.com/x]',
            'self stub': '[[concepts/stub.md]]',
            'root file': '[source: notes.md]',
        }
        for label, cite in cases.items():
            body = f'# A\n\n- Renewal runs to 2029-01-01 {cite}\n'
            result = icm_write.write(self.root, 'concepts/bypass.md', note(body=body))
            self.assertEqual(result['status'], 'stub', label)
            self.assertIn('status: stub', (self.root / 'concepts/bypass.md').read_text(), label)
            self.assertTrue(result['problems'], label)

    def test_edit_and_append_cannot_keep_verified_over_a_fabricated_quote(self):
        self.assertEqual(icm_write.write(self.root, 'concepts/renewal.md', note())['status'], 'verified')
        edited = icm_write.edit(self.root, 'concepts/renewal.md', 'Renewal runs', 'Lease runs')
        self.assertEqual(edited['status'], 'stub', edited)
        self.assertIn('status: stub', (self.root / 'concepts/renewal.md').read_text())
        self.assertNotIn('status: verified', (self.root / 'concepts/renewal.md').read_text())
        icm_write.write(self.root, 'concepts/renewal.md', note())
        appended = icm_write.append(self.root, 'concepts/renewal.md',
                                    ['"Renewal ends in 2031" (notes 12:00)'])
        self.assertEqual(appended['status'], 'stub', appended)
        self.assertIn('status: stub', (self.root / 'concepts/renewal.md').read_text())

    def test_a_quote_must_match_whole_words(self):
        (self.root / 'sources/raw/soil.md').write_text('The soil was dry in August.\n')
        result = icm_write.audit(self.root, 'concepts/q.md',
                                 '---\ntype: claim\ndescription: q\nstatus: verified\n---\n\n'
                                 '"oil was dry" (soil)\n')
        self.assertEqual(result['status'], 'stub')
        self.assertTrue(any('not found' in problem for problem in result['problems']), result)


class WriterAndWalk(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        for folder in ('sources/raw', 'concepts', '_meta'):
            (self.root / folder).mkdir(parents=True, exist_ok=True)
        (self.root / 'sources/raw/call.md').write_text('[00:10] The launch is in June.\n')
        (self.root / 'AGENTS.md').write_text('# catalog\n')

    def test_writer_dispatches_the_model_verbs_and_reports_rejections(self):
        writer = icm_write.Writer(self.root)
        good = writer.dispatch('memory_write', {
            'path': 'concepts/launch.md',
            'content': note(body='# L\n\n- "The launch is in June" (call 00:10)\n')})
        self.assertIn('verified', good)
        self.assertEqual(writer.writes, ['concepts/launch.md'])
        bad = writer.dispatch('memory_write', {'path': '_meta/x.md', 'content': note()})
        self.assertIn('Error' if bad.startswith('Error') else 'Rejected', bad)
        self.assertEqual(writer.rejections[0]['path'], '_meta/x.md')
        self.assertEqual(writer.dispatch('memory_done', {'note': 'filed the launch'}), 'Filed.')
        self.assertEqual(writer.notes, ['filed the launch'])

    def test_walk_can_file_notes_and_stop_at_the_write_budget(self):
        base = Path(self.folder.name) / 'memory'
        mem = icm_memory.init(base, 'ada')
        (mem / 'sources' / 'raw').mkdir(parents=True, exist_ok=True)
        (mem / 'sources/raw/call.md').write_text('[00:10] The launch is in June.\n')
        calls = {'n': 0}

        def complete(system, messages, tools):
            calls['n'] += 1
            names = {tool['name'] for tool in tools}
            self.assertIn('memory_write', names)
            if calls['n'] == 1:
                return {'tool_calls': [{'name': 'memory_write', 'input': {
                    'path': 'concepts/launch.md',
                    'content': note(body='# L\n\n- "The launch is in June" (call 00:10)\n')}}]}
            if calls['n'] == 2:
                return {'tool_calls': [{'name': 'memory_write', 'input': {
                    'path': '_meta/bad.md', 'content': note()}}]}
            return {'tool_calls': [{'name': 'answer', 'input': {'answer': 'June.'}}]}

        result = icm_memory.walk(base, 'ada', 'when is the launch?', complete, writes=True)
        self.assertEqual(result['writes'], ['concepts/launch.md'])
        self.assertEqual(len(result['rejections']), 1)
        self.assertEqual(result['hypothesis'], 'June.')
        self.assertTrue((mem / 'concepts/launch.md').is_file())

    def test_walk_without_writes_offers_read_tools_only(self):
        base = Path(self.folder.name) / 'memory2'
        icm_memory.init(base, 'ada')

        def complete(system, messages, tools):
            self.assertNotIn('memory_write', {tool['name'] for tool in tools})
            return {'tool_calls': [{'name': 'answer', 'input': {'answer': 'nothing yet'}}]}

        result = icm_memory.walk(base, 'ada', 'what do I know?', complete)
        self.assertNotIn('writes', result)
        self.assertEqual(result['hypothesis'], 'nothing yet')

    def test_writer_snapshot_counts_files_and_bytes(self):
        writer = icm_write.Writer(self.root)
        writer.dispatch('memory_write', {'path': 'concepts/launch.md',
                                         'content': note(body='# L\n\n- "The launch is in June" (call 00:10)\n')})
        snapshot = writer.snapshot()
        self.assertIn('concepts/launch.md', snapshot['files'])
        self.assertGreater(snapshot['total_bytes'], 0)
        self.assertEqual(icm_write.digest('a'), icm_write.digest('a'))
        self.assertNotEqual(icm_write.digest('a'), icm_write.digest('b'))


if __name__ == '__main__':
    unittest.main()
