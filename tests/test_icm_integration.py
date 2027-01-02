"""Grove wiring: dashboard actions, request validation, settings and assistant chat."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from assistant import Assistant
import dashboard_icm
import icm_forms
import icm_ingest
import icm_memory
import icm_workspace
import icm_write
import request_validation
import user_settings


class DashboardICM(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.cfg = {'icm_root': str(self.root / 'icm-memory'), 'icm': {'enabled': True, 'budget_chars': 1200}}

    def call(self, action, chat_db=None, **extra):
        return dashboard_icm.handle_icm(dict(action=action, session='owner', **extra),
                                        self.cfg, 'owner', chat_db=chat_db)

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


    def test_forms_quotes_audit_viz_and_measure_actions(self):
        built = self.call('icmWorkspaceBuild', name='course', form='bundle')
        self.assertEqual(built['form'], 'bundle')
        root = Path(built['path'])
        quotes = self.call('icmQuotes', name='course')
        self.assertTrue(quotes['ok'])
        self.assertEqual(quotes['quotes'], 0)
        audit = self.call('icmWorkspaceAudit', name='course')
        self.assertEqual(audit['form'], 'bundle')
        self.assertTrue(audit['ok'])
        (root / 'sources/raw/talk.txt').write_text('[00:10] I budget with envelopes.\n')
        (root / 'concepts/envelopes.md').write_text(
            '---\ntype: concept\n---\n\n# Envelopes\n\n## In their words\n\n'
            '- "I budget with envelopes" (talk 00:10)\n')
        self.assertEqual(self.call('icmQuotes', name='course')['quotes'], 1)
        (root / 'concepts/envelopes.md').write_text(
            '---\ntype: concept\n---\n\n# Envelopes\n\n## In their words\n\n'
            '- "I never budget" (talk 00:10)\n')
        broken = self.call('icmQuotes', name='course')
        self.assertFalse(broken['ok'])
        viz = self.call('icmViz', name='course')
        self.assertIn('<svg', viz['html'])
        self.assertTrue((root / viz['path']).is_file())
        icm_memory.file_turn(self.root / 'icm-memory', 'owner', 'I prefer metric units.', 'Noted.', turn_id=1)
        measured = self.call('icmMeasure')
        self.assertTrue(measured['measured'])
        self.assertGreater(measured['workspace_chars'], 0)
        with self.assertRaisesRegex(ValueError, 'local-only'):
            dashboard_icm.handle_icm(dict(action='icmViz', session='owner', name='course'),
                                     self.cfg, 'owner', preview=True)
        with self.assertRaises(ValueError):
            self.call('icmWorkspaceBuild', name='bad', form='blueprint')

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
        for action in ('icmWorkspaceAudit', 'icmQuotes', 'icmViz'):
            with self.subTest(action=action), self.assertRaises(request_validation.RequestValidationError):
                request_validation.validate_request({'action': action, 'session': 'owner'})

    def test_write_verify_and_ingest_actions(self):
        icm_memory.init(self.root / 'icm-memory', 'owner')
        session = icm_memory.session_root(self.root / 'icm-memory', 'owner')
        (session / 'sources/raw').mkdir(parents=True, exist_ok=True)
        (session / 'sources/raw/notes.md').write_text('Renewal runs to 2027-06-30.\n')
        written = self.call('icmWrite', path='topics/acme.md', content=(
            '---\ntype: note\ndescription: renewal\nstatus: verified\n---\n\n'
            '# Acme\n\n- "Renewal runs to 2027-06-30" (notes) [source: sources/raw/notes.md]\n'))
        self.assertEqual(written['status'], 'verified')
        self.assertTrue((session / 'topics/acme.md').is_file())
        refused = self.call('icmWrite', path='_meta/schema.md', content='---\ntype: note\n---\n\n# x\n')
        self.assertFalse(refused['ok'])
        verified = self.call('icmVerify')
        self.assertEqual(verified['notes'], 1)
        self.assertEqual(verified['verified'], 1)

        db = self.root / 'assistant.db'
        self.bot = Assistant({'models': {}, 'profiles': {}, 'index': False,
                              'packs_db': str(self.root / 'packs.db')}, str(db))
        from memory import history
        history(str(db), 'owner', append=('when is the renewal?', 'June 2027.'))
        report = self.call('icmIngest', chat_db=str(db), dry_run=True)
        self.assertTrue(report['dry_run'])
        self.assertIn('Nothing written yet', report['summary'])
        report = self.call('icmIngest', chat_db=str(db), dry_run=False)
        self.assertGreaterEqual(report['totals']['written'], 1)
        self.assertIn('Imported into', report['summary'])
        self.assertIn('turns', report['available'])
        with self.assertRaises(ValueError):
            self.call('icmIngest', sources=['everything'])
        with self.assertRaisesRegex(ValueError, 'local-only'):
            dashboard_icm.handle_icm(dict(action='icmIngest', session='owner'), self.cfg, 'owner', preview=True)
        built = self.call('icmWorkspaceBuild', name='bundle ws', form='bundle')
        self.assertEqual(built['form'], 'bundle')
        into = self.call('icmIngest', chat_db=str(db), name='bundle ws', sources=['turns'])
        self.assertEqual(into['form'], 'bundle')
        self.assertTrue((Path(built['path']) / 'sources/raw/turns-assistant.md').is_file())
        workspace_verify = self.call('icmVerify', name='bundle ws')
        # A raw copy is verbatim source text, not a note: verify checks claims, so a
        # bundle holding only imported sources has nothing to check, and is ok.
        self.assertEqual(workspace_verify['notes'], 0)
        self.assertTrue(workspace_verify['ok'], workspace_verify['problems'])

    def test_pipeline_workspace_ships_the_setup_and_status_assets(self):
        built = self.call('icmWorkspaceBuild', name='run', form='pipeline', stages=['gather'])
        root = Path(built['path'])
        for rel in ('setup/questionnaire.md', 'skills/README.md', '_tools/status.py'):
            self.assertTrue((root / rel).is_file(), rel)
        contract = (root / 'stages/01_gather/CONTEXT.md').read_text()
        self.assertIn('## Checkpoints', contract)
        self.assertIn('## Audit', contract)
        diagram = self.call('icmWorkspaceStatus', name='run')['diagram']
        self.assertIn('[01_gather]', diagram)
        self.assertIn('PENDING', diagram)
        (root / 'stages/01_gather/output/notes.md').write_text('# notes\n')
        self.assertIn('COMPLETE', icm_workspace.diagram(root))
        self.assertIn('[01_gather]', self.call('icmWorkspaceAudit', name='run')['diagram'])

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

    def test_chat_can_build_forms_audit_quotes_and_measure(self):
        route, built = self.bot.ask('/icm new library clients', 'owner', 'Test model', 'Default')
        self.assertEqual(route, 'ICM workspace')
        self.assertIn('library', built)
        route, listed = self.bot.ask('/icm workspaces', 'owner', 'Test model', 'Default')
        self.assertIn('clients (library)', listed)
        route, audited = self.bot.ask('/icm audit clients', 'owner', 'Test model', 'Default')
        self.assertIn('walk test pass', audited)
        route, quotes = self.bot.ask('/icm quotes clients', 'owner', 'Test model', 'Default')
        self.assertIn('quotes checked', quotes)
        route, viz = self.bot.ask('/icm viz clients', 'owner', 'Test model', 'Default')
        self.assertIn('_map.html', viz)
        with patch.object(self.bot, '_model_answer', return_value=('Test model', 'Noted.')):
            self.bot.ask('I prefer metric units.', 'owner', 'Test model', 'Default')
        route, measured = self.bot.ask('/icm measure what units', 'owner', 'Test model', 'Default')
        self.assertIn('below the whole memory', measured)

    def test_chat_can_write_verify_and_ingest(self):
        route, reply = self.bot.ask('/icm write topics/acme.md :: - Renewal runs to 2027-06-30',
                                    'owner', 'Test model', 'Default')
        self.assertEqual(route, 'ICM memory')
        self.assertIn('stub', reply)
        session = icm_memory.session_root(self.root / 'icm-memory', 'owner')
        self.assertTrue((session / 'topics/acme.md').is_file())
        route, usage = self.bot.ask('/icm write', 'owner', 'Test model', 'Default')
        self.assertIn('name where it goes', usage.lower())
        route, verified = self.bot.ask('/icm verify', 'owner', 'Test model', 'Default')
        self.assertIn('typed note', verified)
        with patch.object(self.bot, '_model_answer', return_value=('Test model', 'Noted.')):
            self.bot.ask('I prefer metric units.', 'owner', 'Test model', 'Default')
        route, planned = self.bot.ask('/icm ingest plan', 'owner', 'Test model', 'Default')
        self.assertIn('Plan:', planned)
        route, imported = self.bot.ask('/icm ingest turns', 'owner', 'Test model', 'Default')
        self.assertIn('Imported into', imported)
        route, bad = self.bot.ask('/icm ingest nonsense', 'owner', 'Test model', 'Default')
        self.assertIn('Unknown source', bad)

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
