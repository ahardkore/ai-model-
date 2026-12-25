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
        self.assertEqual([item['id'] for item in skills], [
            'scope-and-plan', 'systematic-debugging', 'test-first',
            'evidence-before-completion', 'review-diff', 'owner-controls'])
        self.assertTrue(all(set(item) == {'id', 'title', 'description'} for item in skills))
        self.assertTrue(all(item['title'] and item['description'] for item in skills))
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
