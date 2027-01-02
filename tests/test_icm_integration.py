"""Grove wiring: dashboard actions, request validation, settings and assistant chat."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from assistant import Assistant
import dashboard_icm
import icm_memory
import icm_workspace
import request_validation
import user_settings


class DashboardICM(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.cfg = {'icm_root': str(self.root / 'icm-memory'), 'icm': {'enabled': True, 'budget_chars': 1200}}

    def call(self, action, **extra):
        return dashboard_icm.handle_icm(dict(action=action, session='owner', **extra), self.cfg, 'owner')

    def test_status_read_edit_and_preview_block(self):
        status = self.call('icmStatus')
        self.assertFalse(status['initialized'])
        icm_memory.file_turn(self.root / 'icm-memory', 'owner',
                             'I prefer metric units.', 'Noted.', turn_id=1)
        status = self.call('icmStatus')
        self.assertTrue(status['initialized'])
        self.assertTrue(status['walk']['ok'])
        self.assertIn('topics/preferences.md', status['leaves'])
        text = self.call('icmRead', path='topics/preferences.md')['text']
        self.assertIn('metric units', text)
        self.assertTrue(self.call('icmEdit', path='topics/preferences.md',
                                  content='---\ntitle: Preference\n---\n\n- Preference: imperial units\n')['saved'])
        self.assertIn('imperial units', self.call('icmRead', path='topics/preferences.md')['text'])
        with self.assertRaises(ValueError):
            self.call('icmEdit', path='../AGENTS.md', content='bad')
        with self.assertRaisesRegex(ValueError, 'local-only'):
            dashboard_icm.handle_icm(dict(action='icmEdit', session='owner',
                                          path='topics/preferences.md', content='bad'),
                                     self.cfg, 'owner', preview=True)
        self.assertTrue(self.call('icmStatus')['walk']['ok'])

    def test_workspace_build_status_check_archive_and_plan(self):
        built = self.call('icmWorkspaceBuild', name='digest', stages=['draft'])
        self.assertTrue(built['walk']['ok'])
        self.assertEqual(self.call('icmWorkspaceList')['workspaces'][0]['name'], icm_workspace._slug('digest'))
        checked = self.call('icmWorkspaceCheck', name='digest', verdict='pass')
        self.assertEqual(checked['verdict'], 'pass')
        inspected = self.call('icmWorkspaceStatus', name='digest')
        self.assertTrue(inspected['walk']['ok'])
        archived = self.call('icmWorkspaceArchive', name='digest')
        self.assertEqual(len(archived['moved']), 1)
        self.assertIn('02_check-check.md', archived['moved'][0])
        plan = self.call('icmRestructurePlan', path='.')
        self.assertFalse(plan['moved'])
        self.assertGreater(plan['files'], 100)
        with self.assertRaises(ValueError):
            self.call('icmRestructurePlan', path='../../etc')
        with self.assertRaisesRegex(ValueError, 'local-only'):
            dashboard_icm.handle_icm(dict(action='icmWorkspaceBuild', session='owner', name='blocked'),
                                     self.cfg, 'owner', preview=True)


    def test_tidy_brief_save_and_system_map_actions(self):
        icm_memory.file_turn(self.root / 'icm-memory', 'owner',
                             'I prefer metric units.', 'Noted.', turn_id=1)
        leaf = icm_memory.session_root(self.root / 'icm-memory', 'owner') / 'topics/preferences.md'
        leaf.write_text(leaf.read_text() + '- Preference: metric units\n')
        tidy = self.call('icmTidy')
        self.assertTrue(tidy['tidied'])
        self.assertGreaterEqual(tidy['deduped'], 1)
        built = self.call('icmWorkspaceBuild', name='digest', stages=['draft'])
        self.assertEqual(built['shape'], 'specialist')
        brief = self.call('icmWorkspaceBrief', name='digest')
        self.assertEqual(brief['stage'], '01_draft')
        self.assertIn('ICM stage brief', brief['text'])
        saved = self.call('icmWorkspaceSave', name='digest', content='# Result\n\nText.\n')
        self.assertIn('output.md', saved['path'])
        mapped = self.call('icmSystemMap', path='.')
        self.assertFalse(mapped['moved'])
        self.assertIn('System map', mapped['text'])
        for action, extra in (('icmTidy', {}), ('icmWorkspaceSave', {'name': 'digest', 'content': 'x'})):
            with self.subTest(action=action), self.assertRaisesRegex(ValueError, 'local-only'):
                dashboard_icm.handle_icm(dict(action=action, session='owner', **extra),
                                         self.cfg, 'owner', preview=True)
        with self.assertRaises(ValueError):
            self.call('icmSystemMap', path='../../etc')

    def test_tidy_without_memory_reports_cleanly(self):
        with self.assertRaisesRegex(ValueError, 'No context memory'):
            self.call('icmTidy')

    def test_actions_are_registered_in_request_validation(self):
        for action in dashboard_icm.ICM_ACTIONS:
            self.assertIn(action, request_validation.ACTIONS)
        request_validation.validate_request({'action': 'icmStatus', 'session': 'owner'})
        with self.assertRaises(request_validation.RequestValidationError):
            request_validation.validate_request({'action': 'icmEdit', 'session': 'owner', 'path': 'a.md'})
        with self.assertRaises(request_validation.RequestValidationError):
            request_validation.validate_request({'action': 'icmWorkspaceBuild', 'session': 'owner',
                                                 'name': 'x', 'stages': 'not-a-list'})
        with self.assertRaises(request_validation.RequestValidationError):
            request_validation.validate_request({'action': 'icmWorkspaceBrief', 'session': 'owner'})
        with self.assertRaises(request_validation.RequestValidationError):
            request_validation.validate_request({'action': 'icmWorkspaceSave', 'session': 'owner',
                                                 'name': 'x'})

    def test_settings_validate_icm(self):
        user_settings.validate('settings', {'icm': {'enabled': True, 'budget_chars': 1200}})
        for bad in ({'icm': True}, {'icm': {'enabled': 'yes'}}, {'icm': {'budget_chars': 10}},
                    {'icm': {'budget_chars': True}}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                user_settings.validate('settings', bad)


class AssistantChatWiring(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.cfg = {'models': {'Test model': 'ollama:fake'}, 'profiles': {'Default': ''},
                    'index': False, 'packs_db': str(self.root / 'packs.db'),
                    'icm_root': str(self.root / 'icm-memory'), 'icm': {'enabled': True, 'budget_chars': 1200}}
        self.bot = Assistant(self.cfg, str(self.root / 'assistant.db'))

    def test_chat_files_turns_and_injects_bounded_leaf_context_next_time(self):
        policies = []

        def answer(model, text, policy, recent, profile, grounding, handoff=False, auto=False):
            policies.append(policy)
            return 'Test model', 'Acknowledged.'

        with patch.object(self.bot, '_model_answer', side_effect=answer):
            self.bot.ask('My name is Ada. I prefer metric units.', 'owner', 'Test model', 'Default')
            self.assertEqual(len(policies), 1)
            self.assertNotIn('Context memory', policies[0])  # no catalog overhead before filing
            self.bot.ask('What units do I prefer?', 'owner', 'Test model', 'Default')
        self.assertEqual(len(policies), 2)
        self.assertIn('Context memory (plain files', policies[1])
        self.assertIn('metric units', policies[1])
        self.assertLessEqual(len(policies[1].split('Context memory (plain files')[1]), 1300)
        self.assertEqual(icm_memory.stats(self.root / 'icm-memory', 'owner')['turns_filed'], 2)
        route, reply = self.bot.ask('/icm status', 'owner', 'Test model', 'Default')
        self.assertEqual(route, 'ICM memory')
        self.assertIn('2 turns filed', reply)

    def test_chat_can_brief_and_save_a_stage_workspace(self):
        folder = icm_memory.workspace_base(self.root / 'icm-memory')
        built = icm_workspace.build(folder, 'Digest', stages=['draft'])
        root = Path(built['path'])
        with patch.object(self.bot, '_model_answer', return_value=('Test model', 'Stage result text.')):
            route, reply = self.bot.ask('Draft the digest from the inputs.', 'owner', 'Test model', 'Default')
        self.assertEqual(reply, 'Stage result text.')
        route, brief = self.bot.ask('/icm brief digest', 'owner', 'Test model', 'Default')
        self.assertEqual(route, 'ICM workspace')
        self.assertIn('ICM stage brief', brief)
        route, saved = self.bot.ask('/icm save digest', 'owner', 'Test model', 'Default')
        self.assertIn('output.md', saved)
        self.assertTrue((root / 'stages/01_draft/output/output.md').is_file())
        self.assertIn('Stage result text.', (root / 'stages/01_draft/output/output.md').read_text())
        route, checked = self.bot.ask('/icm check digest pass', 'owner', 'Test model', 'Default')
        self.assertIn('Recorded', checked)
        route, listed = self.bot.ask('/icm workspaces', 'owner', 'Test model', 'Default')
        self.assertIn('digest', listed)

    def test_run_command_executes_one_stage_in_a_fresh_context(self):
        folder = icm_memory.workspace_base(self.root / 'icm-memory')
        built = icm_workspace.build(folder, 'Digest', stages=['draft'])
        root = Path(built['path'])
        seen = []

        def answer(model, text, policy, recent, profile, grounding, handoff=False, auto=False):
            seen.append({'text': text, 'policy': policy, 'recent': recent})
            return 'Test model', 'Stage output from the model.'

        with patch.object(self.bot, '_model_answer', side_effect=answer):
            route, reply = self.bot.ask('/icm run digest', 'owner', 'Test model', 'Default')
        self.assertEqual(route, 'ICM workspace')
        self.assertEqual(len(seen), 1)
        self.assertIn('ICM stage brief', seen[0]['text'])
        self.assertEqual(seen[0]['recent'], [])
        self.assertNotIn('Context memory (plain files', seen[0]['policy'])
        self.assertTrue((root / 'stages/01_draft/output/output.md').is_file())
        self.assertIn('Stage output from the model.', reply)
        self.assertIn('/icm check digest pass', reply)
        route, missing = self.bot.ask('/icm run nope', 'owner', 'Test model', 'Default')
        self.assertIn('No stage workspace named', missing)

    def test_disabling_icm_stops_filing_and_retrieval(self):
        self.cfg['icm']['enabled'] = False
        policies = []

        def answer(model, text, policy, recent, profile, grounding, handoff=False, auto=False):
            policies.append(policy)
            return 'Test model', 'Acknowledged.'

        with patch.object(self.bot, '_model_answer', side_effect=answer):
            self.bot.ask('I prefer metric units.', 'owner', 'Test model', 'Default')
        self.assertFalse((self.root / 'icm-memory').exists())
        self.assertNotIn('Context memory', policies[0])

    def test_clear_removes_memory_and_blocks_stale_filing(self):
        with patch.object(self.bot, '_model_answer', return_value=('Test model', 'Acknowledged.')):
            self.bot.ask('I prefer metric units.', 'owner', 'Test model', 'Default')
        self.assertTrue(icm_memory.session_root(self.root / 'icm-memory', 'owner').exists())
        from memory import history
        history(self.bot.db, 'owner', clear=True)
        icm_memory.clear(self.cfg['icm_root'], 'owner')
        self.assertFalse(icm_memory.session_root(self.root / 'icm-memory', 'owner').exists())
        # A stale generation captured before clear must not refile into the cleared workspace.
        self.bot._icm_generation = 0
        self.bot._icm_file_turn('owner', 'I prefer metric units.', 'Acknowledged.')
        self.assertFalse(icm_memory.session_root(self.root / 'icm-memory', 'owner').exists())


if __name__ == '__main__':
    unittest.main()
