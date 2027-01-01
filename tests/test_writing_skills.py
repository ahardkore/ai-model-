"""Writing skills catalog: shape, deterministic selection, draft wiring."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import writing_skills


class WritingCatalogTests(unittest.TestCase):
    def test_catalog_shape_and_bounds(self):
        rows = writing_skills.catalog()
        self.assertEqual(len(rows), 20)
        ids = [row['id'] for row in rows]
        self.assertEqual(len(set(ids)), 20)
        for key, (title, description, guidance, triggers) in writing_skills._SKILLS.items():
            self.assertTrue(key.startswith('write-'))
            self.assertTrue(title and description and guidance)
            self.assertLessEqual(len(guidance), 240)
            self.assertTrue(triggers)
            self.assertEqual((title, description),
                             next((r['title'], r['description']) for r in rows if r['id'] == key))

    def test_dialogue_context_selects_dialogue_skill(self):
        chosen = writing_skills.select('Write dialogue for this scene, they argue about the letter')
        self.assertIn('write-dialogue', chosen[:2])

    def test_empty_context_uses_defaults(self):
        self.assertEqual(writing_skills.select(''),
                         ['write-voice-consistency', 'write-continuity'])

    def test_contextual_is_bounded_and_never_copies_input(self):
        text = writing_skills.contextual('zzqqxx dialogue with secret-token-123')
        self.assertTrue(text.startswith('Grove writing skills (advisory): '))
        self.assertNotIn('secret-token-123', text)
        self.assertNotIn('zzqqxx', text)
        self.assertEqual(text, writing_skills.contextual('zzqqxx dialogue with secret-token-123'),
                         'selection is deterministic')


class DraftWiringTests(unittest.TestCase):
    def test_draft_writing_policy_includes_writing_skills(self):
        from assistant import Assistant
        with TemporaryDirectory() as folder:
            root = Path(folder)
            cfg = dict(models={'M': 'ollama:fake'}, profiles={'Default': 'Be helpful.'}, knowledge={})
            bot = Assistant(cfg, str(root / 'assistant.db'))
            with patch('ollama88.complete', return_value='Some prose.') as complete:
                result = bot.draft_writing(
                    'M', 'Write dialogue for the argument scene', 'notes', 'excerpt')
            self.assertEqual(result, 'Some prose.')
            policy = complete.call_args.args[2]
            self.assertIn('Grove writing skills (advisory):', policy)
            self.assertIn('make dialogue sound spoken', policy)
            bot.release_engine()


if __name__ == '__main__':
    unittest.main()
