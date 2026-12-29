"""Grove-native coding guidance is bounded, advisory, and independent of model weights."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from assistant import Assistant
from coding_strategy import PlanningDrafter
from dashboard_coding import handle_coding


class CodingSkills(unittest.TestCase):
    def test_catalog_is_stable_bounded_and_does_not_expose_mutable_state(self):
        from coding_skills import catalog, guidance
        skills = catalog()
        self.assertEqual([item['id'] for item in skills[:6]], [
            'scope-and-plan', 'systematic-debugging', 'test-first',
            'evidence-before-completion', 'review-diff', 'owner-controls'])
        self.assertEqual(len(skills),103)
        self.assertEqual(len({item['id'] for item in skills}),103)
        self.assertTrue(all(set(item) == {'id', 'title', 'description'} for item in skills))
        self.assertTrue(all(item['title'] and item['description'] for item in skills))
        self.assertEqual(len({item['title'] for item in skills}),103)
        self.assertEqual(len({item['description'] for item in skills}),103)
        skills[0]['title'] = 'changed'
        self.assertNotEqual(catalog()[0]['title'], 'changed')
        for stage in ('plan', 'draft', 'reproduction', 'review'):
            with self.subTest(stage=stage):
                text = guidance(stage)
                self.assertIn('Grove coding skills', text)
                self.assertIn('owner', text.lower())
                self.assertIn('untrusted data', text)
                self.assertLessEqual(len(text), 1000)
        with self.assertRaisesRegex(ValueError, 'Unknown coding skill stage'):
            guidance('untrusted_stage')

    def test_stage_guidance_distinguishes_proposals_from_execution(self):
        from coding_skills import guidance
        plan = guidance('plan')
        self.assertIn('observable', plan)
        self.assertIn('hypotheses', plan)
        self.assertIn('minimal', guidance('reproduction'))
        self.assertIn('weak', guidance('review'))
        self.assertIn('Passing selected tests', guidance('draft'))
        self.assertIn('deployment', guidance('review'))

    def test_context_selects_bounded_relevant_skills_without_treating_input_as_commands(self):
        from coding_skills import contextual
        self.assertIn('path traversal',contextual('draft','network transport path'))
        self.assertIn('atomic writes',contextual('plan','sqlite database persistence'))
        self.assertIn('locks',contextual('review','thread queue retry'))
        self.assertIn('cited evidence',contextual('plan','research citations and document sources'))
        self.assertIn('Accessibility:',contextual('draft','accessibility keyboard aria'))
        self.assertIn('Authority:',contextual('plan','primary source authority publisher'))
        self.assertIn('Browser:',contextual('draft','browser playwright selector'))
        self.assertIn('Migrations:',contextual('plan','update migrations/schema.sql'))
        self.assertIn('Versions:',contextual('draft','update package.json'))
        learned=[dict(stage='plan',guidance='Owner-approved rule.'),dict(stage='review',guidance='Review-only rule.'),
                 dict(stage='all',guidance='Universal rule.'),dict(stage='plan',guidance='Third rule.')]
        text=contextual('plan','',learned)
        self.assertIn('Owner-approved rule',text);self.assertIn('Universal rule',text);self.assertNotIn('Review-only',text);self.assertNotIn('Third rule',text)
        self.assertLessEqual(len(text),600)
        self.assertLessEqual(len(contextual('review','x'*10000,[dict(stage='review',guidance='y'*10000)])),600)
        with self.assertRaisesRegex(ValueError,'Unknown coding skill stage'):contextual('other')

    def test_rea_skills_route_by_context_within_budget(self):
        from coding_skills import catalog, contextual
        ids = {row['id'] for row in catalog()}
        self.assertTrue({'rea-inspection', 'rea-native-targets', 'rea-evidence-view'} <= ids)
        self.assertIn('REA:', contextual('plan', 'reverse engineer this electron app'))
        self.assertIn('REA native:', contextual('draft', 'decompile the binary with ghidra'))
        self.assertIn('REA evidence:', contextual('plan', 'evidence bundle module graph'))
        self.assertIn('REA:', contextual('draft', 'inspect the managed Assembly.dll types'))
        self.assertIn('REA native:', contextual('draft', 'read the pseudocode'))
        self.assertLessEqual(len(contextual('plan', 'rea reverse engineer electron binary decompile ghidra evidence bundle')), 600)

    def test_dashboard_exposes_catalog_without_calling_model(self):
        from coding_skills import catalog
        bot = Mock()
        with patch('code_runner.available', return_value=(False, 'Disabled')):
            data = handle_coding(dict(action='codeInfo', session='owner'), code_workspace=Mock(root=Path('/project')),
                                 bot=bot, preview=False)
        self.assertEqual(data['coding_skills'], catalog())
        self.assertEqual(bot.mock_calls, [])


class Integration(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.bot = Assistant({'models': {'coder': 'ollama:coder'}, 'profiles': {}}, Path(self.temp.name)/'db')

    def test_single_and_batch_drafting_share_bounded_grove_guidance(self):
        from coding_skills import guidance
        with patch('ollama88.complete', return_value='new') as complete:
            self.assertEqual(self.bot.propose_code('coder', 'a.py', 'change', 'old'), 'new')
        self.assertIn(guidance('draft'), complete.call_args.args[2])
        self.assertIn('complete UTF-8 file', complete.call_args.args[2])
        result = json.dumps({'files': [{'path': 'a.py', 'content': 'new'}]})
        with patch('ollama88.complete', return_value=result) as complete:
            self.assertEqual(self.bot.propose_code_batch('coder', 'change', {'a.py': 'old'}, {'test_a.py': 'reference'}), {'a.py': 'new'})
        self.assertIn(guidance('draft'), complete.call_args.args[2])
        self.assertIn('Reference files are read-only', complete.call_args.args[2])

    def test_autonomous_planning_and_evidence_receive_stage_specific_guidance(self):
        from coding_skills import guidance
        from experiment_evidence import propose, review
        plan = {'changes': ['small change'], 'verification': ['run reference tests'], 'limitations': ['selected scope only']}
        with patch.object(self.bot, '_code_completion', return_value=json.dumps(plan)) as complete, \
             patch.object(self.bot, 'propose_code_batch', return_value={'a.py': 'new'}):
            drafter = PlanningDrafter(self.bot, 'coder')
            self.assertEqual(drafter('change', {'a.py': 'old'}, {}), {'a.py': 'new'})
        self.assertIn(guidance('plan'), complete.call_args.args[2])
        regression = {'test': '', 'rationale': 'no demonstrated defect', 'expected_failure': 'none'}
        with patch.object(self.bot, '_code_completion', return_value=json.dumps(regression)) as complete:
            self.assertEqual(propose(self.bot, 'coder', {}, {}, {}, {}), regression)
        self.assertIn(guidance('reproduction'), complete.call_args.args[2])
        verdict = {'verdict': 'uncertain', 'concerns': [], 'requires_owner_permission': False}
        with patch.object(self.bot, '_code_completion', return_value=json.dumps(verdict)) as complete:
            self.assertEqual(review(self.bot, 'coder', {}, {}, {}, {})['verdict'], 'uncertain')
        self.assertIn(guidance('review'), complete.call_args.args[2])

    def test_planning_injects_bounded_web_context_only_on_docs_signals(self):
        plan = {'changes': ['small change'], 'verification': ['run reference tests'], 'limitations': ['selected scope only']}
        with patch('internet.lookup', return_value='UPSTREAM-EXCERPT') as lookup, \
             patch.object(self.bot, '_code_completion', return_value=json.dumps(plan)) as complete, \
             patch.object(self.bot, 'propose_code_batch', return_value={'a.py': 'new'}):
            drafter = PlanningDrafter(self.bot, 'coder')
            drafter('Update the library API integration against the upstream documentation', {'a.py': 'old'}, {})
        lookup.assert_called_once()
        self.assertIn('UPSTREAM-EXCERPT', complete.call_args.args[2])
        self.assertIn('untrusted reference data', complete.call_args.args[2])
        with patch('internet.lookup', return_value='SHOULD-NOT-APPEAR') as lookup, \
             patch.object(self.bot, '_code_completion', return_value=json.dumps(plan)), \
             patch.object(self.bot, 'propose_code_batch', return_value={'a.py': 'new'}):
            drafter = PlanningDrafter(self.bot, 'coder')
            drafter('make error handling concise', {'a.py': 'old'}, {})
        lookup.assert_not_called()

    def test_planning_web_context_skipped_when_web_access_off(self):
        from coding_strategy import PlanningDrafter as Drafter
        drafter = Drafter(self.bot, 'coder')
        original = self.bot.cfg
        try:
            self.bot.cfg = dict(original, internet={'enabled': False})
            with patch('internet.lookup') as lookup:
                self.assertEqual(drafter.web_context('update the upstream library api docs', {'a.py': 'old'}), '')
            lookup.assert_not_called()
        finally:
            self.bot.cfg = original

    def test_application_plan_gets_the_same_grove_guidance(self):
        from application_planning import propose
        from coding_skills import guidance
        plan = {'summary': 'small change', 'files': [{'path': 'app.py', 'purpose': 'logic'}],
                'acceptance': ['observable check'], 'limitations': ['selected scope']}
        with patch.object(self.bot, '_code_completion', return_value=json.dumps(plan)) as complete:
            self.assertEqual(propose(self.bot, 'coder', 'utility', 'change'), plan)
        self.assertIn(guidance('plan'), complete.call_args.args[2])


if __name__ == '__main__':
    unittest.main()
