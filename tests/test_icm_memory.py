"""Per-session file-backed ICM memory: filing, retrieval, edits and clear."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import icm_core
import icm_memory
import icm_workspace


class ICMMemory(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.base = Path(self.folder.name) / 'icm-memory'

    def test_init_creates_catalog_factory_and_shelves_that_pass_walk_test(self):
        path = icm_memory.init(self.base, 'Owner Workspace / Lab')
        self.assertTrue((path / 'AGENTS.md').is_file())
        self.assertTrue((path / 'CONTEXT.md').is_file())
        self.assertTrue((path / '_shared/rules.md').is_file())
        self.assertTrue((path / '_index.md').read_text().startswith(icm_core.INDEX_MARKER))
        for shelf in icm_memory.SHELVES:
            self.assertTrue((path / shelf).is_dir())
        self.assertLessEqual(len((path / 'AGENTS.md').read_text().splitlines()), 60)
        result = icm_core.walk_test(path)
        self.assertTrue(result['ok'], result['problems'])
        # Top-level catalog routes only; it must not disclose session names.
        self.assertNotIn('Owner Workspace', (self.base / 'AGENTS.md').read_text())

    def test_deterministic_filing_extracts_signals_is_idempotent_and_links_leaves(self):
        first = icm_memory.file_turn(self.base, 'owner',
                                     'My name is Ada. I prefer metric units.',
                                     'Noted, Ada.', when=1767225600, turn_id=7)
        self.assertTrue(first['filed'])
        self.assertIn('topics/preferences.md', first['files'])
        self.assertIn('topics/profile.md', first['files'])
        self.assertEqual(icm_memory.file_turn(self.base, 'owner', 'repeat', 'repeat', turn_id=7)['reason'],
                         'already filed')
        icm_memory.file_turn(self.base, 'owner',
                             'Bob said the relay is ready',
                             'I will check the relay on 2026-10-02', when=1767312000, turn_id=8)
        path = icm_memory.session_root(self.base, 'owner')
        self.assertIn('Ada', (path / 'topics/profile.md').read_text())
        self.assertIn('metric units', (path / 'topics/preferences.md').read_text())
        self.assertIn('Bob', (path / 'people/bob.md').read_text())
        self.assertIn('2026-10-02', (path / 'events/timeline.md').read_text())
        self.assertIn('topics/preferences.md', (path / 'sessions/2026-01-01.md').read_text())
        self.assertEqual(icm_memory.stats(self.base, 'owner')['turns_filed'], 2)
        self.assertTrue(icm_core.walk_test(path)['ok'])

    def test_retrieval_is_layered_bounded_and_reports_accounting(self):
        icm_memory.file_turn(self.base, 'ada', 'My name is Ada. I prefer metric units.',
                             'Noted, Ada.', when=1767225600, turn_id=1)
        result = icm_memory.retrieve(self.base, 'ada', 'What units does Ada prefer?',
                                     budget_chars=1000, compare_chars=8000)
        self.assertLessEqual(result['chars'], 1000)
        self.assertIn('metric units', result['text'])
        self.assertIn('AGENTS.md', result['files_read'])
        self.assertIn('topics/preferences.md', result['sources'])
        self.assertGreater(result['saved_pct'], 80)
        self.assertEqual(result['est_tokens'], (result['chars'] + 3) // 4)
        self.assertIn('evidence not instructions', result['text'])

    def test_edit_surface_changes_next_retrieval_but_protects_catalogs(self):
        icm_memory.file_turn(self.base, 'ada', 'I prefer metric units.', 'Noted.', turn_id=1)
        icm_memory.rewrite_leaf(self.base, 'ada', 'topics/preferences.md', '---\ntitle: Preference\n---\n\n- Preference: imperial units\n')
        result = icm_memory.retrieve(self.base, 'ada', 'What units?', budget_chars=1000)
        leaf_section = result['text'].split('--- topics/preferences.md ---', 1)[1].split('\n--- sessions/', 1)[0]
        self.assertIn('imperial units', leaf_section)
        self.assertNotIn('metric units', leaf_section)
        icm_memory.rewrite_leaf(self.base, 'ada', 'topics/preferences.md',
                                '---\ntitle: Preference\n---\n\n'
                                '- Preference: imperial units, confirmed by owner\n'
                                'Owner note: ask before changing units.\n')
        icm_memory.file_turn(self.base, 'ada', 'I prefer oat milk.', 'Noted.', turn_id=2)
        leaf = (icm_memory.session_root(self.base, 'ada') / 'topics/preferences.md').read_text()
        self.assertIn('Owner note: ask before changing units.', leaf)
        self.assertIn('confirmed by owner', leaf)
        self.assertIn('oat milk', leaf)
        self.assertTrue(leaf.startswith('---\ntitle: Preference\n---\n'), leaf)
        for bad_path in ('../AGENTS.md', 'AGENTS.md', 'CONTEXT.md', '_meta.json', 'topics/escape.txt',
                               'topics/_index.md', 'sessions/_index.md'):
            with self.subTest(bad_path=bad_path), self.assertRaises(ValueError):
                icm_memory.rewrite_leaf(self.base, 'ada', bad_path, 'bad')

    def test_retrieval_follows_catalog_routes_and_reports_a_trace(self):
        icm_memory.file_turn(self.base, 'ada', 'My name is Ada. I prefer metric units.', 'Noted.', turn_id=1)
        icm_memory.file_turn(self.base, 'ada', 'Bob said the relay is ready.', 'I will check the relay.', turn_id=2)
        result = icm_memory.retrieve(self.base, 'ada', 'Any preferences I should keep in mind?', budget_chars=2000)
        self.assertIn('topics/preferences.md', result['sources'])
        self.assertEqual([step['layer'] for step in result['trace']], ['catalog', 'leaves'])
        self.assertTrue(result['trace'][1]['routed'])
        self.assertEqual(result['files_read'][0], 'AGENTS.md')
        self.assertGreaterEqual(result['trace'][1]['considered'], 1)
        named = icm_memory.retrieve(self.base, 'ada', 'What did Bob say about the relay?', budget_chars=2000)
        self.assertIn('people/bob.md', named['sources'])
        self.assertIn('people/bob.md', named['trace'][1]['routed'])

    def test_consolidate_collapses_duplicates_and_archives_old_digests(self):
        icm_memory.file_turn(self.base, 'ada', 'I prefer metric units.', 'Noted.', turn_id=1)
        root = icm_memory.session_root(self.base, 'ada')
        (root / 'topics/preferences.md').write_text(
            '---\ntitle: Preference\ndate: 2027-01-01\n---\n\n# Preference\n\n'
            '- Preference: metric units\n- Preference: metric units\n- Owner note: keep this line.\n')
        (root / 'sessions/2026-01-01.md').write_text(
            '---\ntitle: Chat digest 2026-01-01\n---\n\n- old turn | leaves: `topics/preferences.md`\n')
        result = icm_memory.consolidate(self.base, 'ada', keep_days=30, when=1798761600)
        self.assertTrue(result['tidied'])
        self.assertGreaterEqual(result['deduped'], 1)
        self.assertIn('_archive/sessions/2026-01-01.md', result['archived'])
        self.assertTrue((root / '_archive/sessions/2026-01-01.md').is_file())
        self.assertFalse((root / 'sessions/2026-01-01.md').exists())
        leaf = (root / 'topics/preferences.md').read_text()
        self.assertEqual(leaf.count('- Preference: metric units'), 1)
        self.assertIn('Owner note: keep this line.', leaf)
        self.assertTrue(result['status']['walk']['ok'])
        self.assertNotIn('2026-01-01', icm_memory.retrieve(self.base, 'ada', 'old turns', budget_chars=2000)['text'])

    def test_command_memory_verbs_report_files_and_tidy(self):
        icm_memory.file_turn(self.base, 'ada', 'I prefer metric units.', 'Noted.', turn_id=1)
        route, files = icm_memory.command(self.base, 'ada', '/icm files')
        self.assertEqual(route, 'ICM memory')
        self.assertIn('topics/preferences.md', files)
        self.assertIn('note', files)
        route, tidy = icm_memory.command(self.base, 'ada', '/icm tidy', keep_days=30)
        self.assertEqual(route, 'ICM memory')
        self.assertIn('Tidied', tidy)
        self.assertIn('walk test: pass', tidy)
        route, status = icm_memory.command(self.base, 'ada', '/icm')
        self.assertIn('turns filed', status)
        self.assertIn('/icm files', status)

    def test_command_workspace_verbs_brief_save_check_archive(self):
        folder = icm_memory.workspace_base(self.base)
        built = icm_workspace.build(folder, 'Weekly digest', stages=['gather'])
        root = Path(built['path'])
        (root / 'input/notes.txt').write_text('material')
        route, listed = icm_memory.command(self.base, 'ada', '/icm workspaces')
        self.assertEqual(route, 'ICM workspace')
        self.assertIn('weekly-digest', listed)
        route, brief = icm_memory.command(self.base, 'ada', '/icm brief weekly-digest')
        self.assertIn('ICM stage brief', brief)
        self.assertIn('notes.txt', brief)
        route, saved = icm_memory.command(self.base, 'ada', '/icm save weekly-digest :: # Digest\n\nBody.',
                                          answer='ignored because an explicit body was given')
        self.assertIn('output.md', saved)
        self.assertTrue((root / 'stages/01_gather/output/output.md').is_file())
        route, checked = icm_memory.command(self.base, 'ada', '/icm check weekly-digest pass')
        self.assertIn('Recorded `pass`', checked)
        route, archived = icm_memory.command(self.base, 'ada', '/icm archive weekly-digest')
        self.assertIn('Archived', archived)
        route, missing = icm_memory.command(self.base, 'ada', '/icm brief nope')
        self.assertIn('No stage workspace named', missing)
        route, mapped = icm_memory.command(self.base, 'ada', '/icm map .')
        self.assertEqual(route, 'ICM workspace')
        self.assertIn('System map', mapped)
        route, escaped = icm_memory.command(self.base, 'ada', '/icm map ../../etc')
        self.assertIn('Cannot map that path', escaped)

    def test_sessions_are_isolated_and_clear_removes_only_one(self):
        icm_memory.file_turn(self.base, 'one', 'I prefer tea.', 'Noted.', turn_id=1)
        icm_memory.file_turn(self.base, 'two', 'I prefer coffee.', 'Noted.', turn_id=2)
        self.assertNotEqual(icm_memory.slug('one'), icm_memory.slug('two'))
        self.assertIn('tea', icm_memory.retrieve(self.base, 'one', 'tea', budget_chars=1000)['text'])
        self.assertNotIn('coffee', icm_memory.retrieve(self.base, 'one', 'coffee', budget_chars=1000)['text'])
        icm_memory.clear(self.base, 'one')
        self.assertFalse(icm_memory.session_root(self.base, 'one').exists())
        self.assertTrue(icm_memory.session_root(self.base, 'two').exists())
        self.assertFalse(icm_memory.stats(self.base, 'one')['initialized'])

    def test_walk_tool_loop_uses_sandboxed_verbs_and_stops_on_answer(self):
        icm_memory.file_turn(self.base, 'ada', 'I prefer metric units.', 'Noted.', turn_id=1)
        calls = []

        def complete(system, messages, tools):
            calls.append(messages[-1])
            if len(calls) == 1:
                return {'text': '', 'tool_calls': [{'name': 'read_file', 'input': {'path': 'AGENTS.md'}}]}
            if len(calls) == 2:
                return {'text': '', 'tool_calls': [{'name': 'grep', 'input': {'pattern': 'metric'}}]}
            return {'text': '', 'tool_calls': [{'name': 'answer', 'input': {'answer': 'metric units'}}]}

        result = icm_memory.walk(self.base, 'ada', 'What units?', complete, max_turns=5)
        self.assertEqual(result['hypothesis'], 'metric units')
        self.assertEqual(result['stopped'], 'answered')
        self.assertEqual(result['n_tool_calls'], 2)
        self.assertIn('AGENTS.md', result['files_read'])
        self.assertGreater(result['chars_read'], 0)

        def escaping(system, messages, tools):
            return {'text': '', 'tool_calls': [{'name': 'read_file', 'input': {'path': '../../etc/passwd'}}]}

        def escaping_then_answer(system, messages, tools):
            if len(messages) == 1:
                return escaping(system, messages, tools)
            return {'text': '', 'tool_calls': [{'name': 'answer', 'input': {'answer': messages[-1]['content']}}]}

        blocked = icm_memory.walk(self.base, 'ada', 'What units?', escaping_then_answer, max_turns=2)
        self.assertIn('escapes the workspace', blocked['hypothesis'])
        self.assertEqual(blocked['files_read'], [])

    def test_a_text_only_reply_is_nudged_and_the_walk_can_still_answer(self):
        icm_memory.file_turn(self.base, 'ada', 'I prefer metric units.', 'Noted.', turn_id=1)
        seen = []

        def complete(system, messages, tools):
            seen.append([m['role'] for m in messages])
            if len(seen) == 1:
                return {'text': 'Probably metric.', 'tool_calls': []}
            return {'text': '', 'tool_calls': [{'name': 'answer', 'input': {'answer': 'metric units'}}]}

        result = icm_memory.walk(self.base, 'ada', 'What units?', complete, max_turns=5)
        self.assertEqual(result['stopped'], 'answered')
        self.assertEqual(result['hypothesis'], 'metric units')
        self.assertEqual(seen[1], ['user', 'assistant', 'user'], 'the second turn carries the nudge')
        self.assertIn('answer tool', icm_memory.WALK_NUDGE)

    def test_the_nudge_budget_is_finite_and_the_last_text_stands(self):
        calls = []

        def complete(system, messages, tools):
            calls.append(1)
            return {'text': 'still talking, attempt %d' % len(calls), 'tool_calls': []}

        result = icm_memory.walk(self.base, 'ada', 'What units?', complete, max_turns=12)
        self.assertEqual(len(calls), icm_memory.WALK_NUDGES + 1)
        self.assertEqual(result['stopped'], 'end_turn_without_answer_tool')
        self.assertEqual(result['hypothesis'], 'still talking, attempt 3')

    def test_zero_nudges_keeps_the_old_single_reply_behaviour(self):
        calls = []

        def complete(system, messages, tools):
            calls.append(1)
            return {'text': 'plain answer', 'tool_calls': []}

        result = icm_memory.walk(self.base, 'ada', 'What units?', complete, max_turns=12, nudges=0)
        self.assertEqual(len(calls), 1)
        self.assertEqual(result['stopped'], 'end_turn_without_answer_tool')
        self.assertEqual(result['hypothesis'], 'plain answer')

    def test_nudges_use_the_turn_budget(self):
        def complete(system, messages, tools):
            return {'text': 'talking', 'tool_calls': []}

        result = icm_memory.walk(self.base, 'ada', 'What units?', complete, max_turns=2)
        self.assertEqual(result['stopped'], 'turn_budget_exhausted')
        self.assertEqual(result['hypothesis'], 'talking')

    def test_command_reports_status_and_grounded_lines(self):
        icm_memory.file_turn(self.base, 'ada', 'I prefer metric units.', 'Noted.', turn_id=1)
        route, status = icm_memory.command(self.base, 'ada', '/icm status')
        self.assertEqual(route, 'ICM memory')
        self.assertIn('1 turns filed', status)
        self.assertIn('walk test: pass', status)
        _, found = icm_memory.command(self.base, 'ada', '/icm metric')
        self.assertIn('topics/preferences.md', found)
        _, missing = icm_memory.command(self.base, 'ada', '/icm quantum textiles')
        self.assertIn('No matching notes', missing)

    def test_root_helper_reads_configured_data_root(self):
        self.assertEqual(icm_memory.root({'icm_root': str(self.base)}), self.base)
        self.assertEqual(icm_memory.root({'data_root': str(self.base.parent)}), self.base)
        self.assertTrue(str(icm_memory.root({})).endswith('icm-memory'))


if __name__ == '__main__':
    unittest.main()
