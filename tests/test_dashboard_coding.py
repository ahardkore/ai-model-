"""Application-level coding actions without an HTTP server or live models."""
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from dashboard_coding import CODING_ACTIONS, handle_coding


class DashboardCoding(unittest.TestCase):
    def setUp(self):
        self.workspace = Mock(root=Path('/project'))
        self.bot = Mock()

    def call(self, action, **extra):
        return handle_coding(dict(action=action, session='owner', **extra),
                             code_workspace=self.workspace, bot=self.bot, preview=False)

    def test_preview_and_missing_workspace_fail_without_side_effects(self):
        for action in CODING_ACTIONS:
            with self.subTest(action=action), self.assertRaisesRegex(ValueError, 'disabled'):
                handle_coding(dict(action=action, session='owner'), code_workspace=self.workspace,
                              bot=self.bot, preview=True)
        with self.assertRaisesRegex(ValueError, 'disabled'):
            handle_coding(dict(action='codeInfo', session='owner'), code_workspace=None,
                          bot=self.bot, preview=False)
        self.assertEqual(self.workspace.mock_calls, [])
        self.assertEqual(self.bot.mock_calls, [])

    def test_unknown_action_cannot_fall_through_to_discard(self):
        with self.assertRaisesRegex(ValueError, 'Unknown coding action'):
            self.call('typo', proposal='token')
        self.assertEqual(self.workspace.mock_calls, [])

    def test_information_and_read_actions_do_not_generate(self):
        from coding_skills import catalog
        with patch('code_runner.available', return_value=(False, 'Disabled')):
            self.assertEqual(self.call('codeInfo'), dict(root='/project', test_ready=False, test_detail='Disabled', coding_skills=catalog()))
        self.workspace.read.return_value = None
        self.assertEqual(self.call('codeRead', path='new.py'), dict(exists=False, content=None))
        self.workspace.read.assert_called_once_with('new.py')
        self.workspace.list_files.return_value = {'files': ['app.py']}
        self.assertEqual(self.call('codeFiles'), {'files': ['app.py']})
        self.workspace.inspect.return_value = {'size': 12}
        self.assertEqual(self.call('codeInspect', path='app.py', strings=True), {'size': 12})
        self.workspace.inspect.assert_called_once_with('app.py', True, False)
        self.assertEqual(self.bot.mock_calls, [])

    def test_draft_does_not_apply_and_preserves_session(self):
        self.workspace.read.return_value = 'old'
        self.bot.propose_code.return_value = 'draft'
        self.workspace.propose.return_value = {'proposal': 'token'}
        result = self.call('codeDraft', path='app.py', model='Local', request='Change it')
        self.assertEqual(result, {'proposal': 'token'})
        self.bot.propose_code.assert_called_once_with('Local', 'app.py', 'Change it', 'old')
        self.workspace.propose.assert_called_once_with('owner', 'app.py', 'old', 'draft')
        self.workspace.apply.assert_not_called()

    def test_batch_validates_targets_and_reference_files(self):
        for paths, references in [([], []), (['a', 'a'], []), (['a'], ['a']), (['a'], ['b', 'b'])]:
            with self.subTest(paths=paths, references=references), self.assertRaises(ValueError):
                self.call('codeDraftBatch', paths=paths, references=references)
        self.workspace.read.return_value = None
        with self.assertRaisesRegex(ValueError, 'Reference files'):
            self.call('codeDraftBatch', paths=['app.py'], references=['README.md'])
        self.bot.propose_code_batch.assert_not_called()
        self.workspace.read.side_effect = lambda path: {'app.py': 'old', 'README.md': 'context'}[path]
        self.bot.propose_code_batch.return_value = {'app.py': 'new'}
        self.workspace.propose_batch.return_value = ['token']
        self.assertEqual(self.call('codeDraftBatch', paths=['app.py'], references=['README.md'],
                                   model='Local', request='Revise'), {'proposals': ['token']})
        self.workspace.propose_batch.assert_called_once_with('owner', [('app.py', 'old', 'new')])
        self.workspace.apply.assert_not_called()

    def test_improve_rejects_invalid_feedback_or_stale_file(self):
        for feedback in (None, '', ' ', 'x'*4001):
            with self.subTest(feedback=str(feedback)[:20]), self.assertRaises(ValueError):
                self.call('codeImprove', proposal='token', feedback=feedback)
        self.workspace.get_proposal.return_value = (None, None, 'app.py', 'old', 'draft')
        self.workspace.read.return_value = 'external edit'
        with self.assertRaisesRegex(ValueError, 'file changed'):
            self.call('codeImprove', proposal='token', feedback='Improve it')
        self.bot.propose_code.assert_not_called()
        self.workspace.read.return_value = 'old'
        self.bot.propose_code.return_value = 'revised'
        self.call('codeImprove', proposal='token', feedback='Improve it', model='Local')
        self.workspace.revise.assert_called_once_with('owner', 'token', 'revised')

    def test_mutation_and_recovery_keep_owner_context(self):
        self.workspace.apply.return_value = 'app.py'
        self.assertEqual(self.call('codeApply', proposal='token'), {'path': 'app.py'})
        self.workspace.apply.assert_called_once_with('owner', 'token')
        self.call('codeRevise', proposal='token', content='edited')
        self.workspace.revise.assert_called_once_with('owner', 'token', 'edited')
        self.assertEqual(self.call('codeDiscard', proposal='token'), {'discarded': True})
        self.workspace.discard.assert_called_once_with('owner', 'token')
        self.call('codeRecover', proposals=['token'])
        self.workspace.recover_proposals.assert_called_once_with('owner', ['token'])

    def test_test_runner_receives_workspace_and_pending_drafts(self):
        with patch('code_runner.run_tests', return_value={'status': 0}) as run:
            self.assertEqual(self.call('codeRun'), {'status': 0})
            run.assert_called_once_with(self.workspace)
            run.reset_mock()
            self.workspace.draft_changes.return_value = [('app.py', 'draft')]
            self.call('codeRunDraft', proposals=['token'])
            self.workspace.draft_changes.assert_called_once_with('owner', ['token'])
            run.assert_called_once_with(self.workspace, drafts=[('app.py', 'draft')])

    def test_explanation_does_not_mutate_workspace(self):
        self.bot.explain_code_inspection.return_value = 'Explanation'
        self.assertEqual(self.call('codeExplain', model='Local', report='Report', question='Why?'),
                         {'answer': 'Explanation'})
        self.bot.explain_code_inspection.assert_called_once_with('Local', 'Report', 'Why?')
        self.assertEqual(self.workspace.mock_calls, [])

    def test_http_dispatch_delegates_payload_and_dependencies(self):
        import dashboard
        handler = object.__new__(dashboard.Handler)
        handler.reply = lambda payload: payload
        req = dict(action='codeRead', session='owner', path='app.py')
        with patch.object(dashboard, 'args', SimpleNamespace(preview=False), create=True), \
             patch.object(dashboard, 'bot', self.bot, create=True), \
             patch.object(dashboard, 'code_workspace', self.workspace), \
             patch.object(dashboard, 'handle_coding', return_value={'content': 'file'}) as handle:
            self.assertEqual(handler.dispatch(req), {'content': 'file'})
        handle.assert_called_once_with(req, code_workspace=self.workspace, bot=self.bot, preview=False)


if __name__ == '__main__':
    unittest.main()
