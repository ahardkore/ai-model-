"""Research skills catalog: shape, selection, research-planning wiring."""
import json
import unittest
from unittest.mock import Mock, patch

import research_skills


class ResearchCatalogTests(unittest.TestCase):
    def test_catalog_shape_and_bounds(self):
        rows = research_skills.catalog()
        self.assertEqual(len(rows), 20)
        ids = [row['id'] for row in rows]
        self.assertEqual(len(set(ids)), 20)
        for key, (title, description, guidance, triggers) in research_skills._SKILLS.items():
            self.assertTrue(key.startswith('research-'))
            self.assertTrue(title and description and guidance)
            self.assertLessEqual(len(guidance), 240)
            self.assertTrue(triggers)

    def test_recency_context_selects_recency_skill(self):
        chosen = research_skills.select('What is the latest version, released recently?')
        self.assertIn('research-recency', chosen[:2])

    def test_empty_context_uses_defaults(self):
        self.assertEqual(research_skills.select(''),
                         ['research-triangulation', 'research-claim-mapping'])

    def test_contextual_never_copies_input(self):
        text = research_skills.contextual('zzqqxx corroborate with secret-token-123')
        self.assertTrue(text.startswith('Grove research skills (advisory): '))
        self.assertNotIn('secret-token-123', text)
        self.assertNotIn('zzqqxx', text)


class ResearchWiringTests(unittest.TestCase):
    def test_run_plan_policy_includes_research_skills(self):
        import research_tasks
        bot = Mock()
        bot.cfg = {'models': {'M': 'ollama:fake'}}
        captured = {}

        def fake_complete(model, location, policy, prompt, max_tokens=None):
            captured['policy'] = policy
            return json.dumps({
                'missing_information': ['What did the latest release change?'],
                'queries': ['latest release changes official documentation'],
            })

        bot._code_completion.side_effect = fake_complete
        with patch('web_access.search', return_value={'results': []}):
            result = research_tasks.run(
                Mock(), 'What changed in the latest release?', bot, 'M', {})
        self.assertIn('Grove research skills (advisory):', captured['policy'])
        self.assertEqual(result['status'], 'no_readable_evidence')


if __name__ == '__main__':
    unittest.main()
