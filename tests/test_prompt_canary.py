"""System-prompt canary: the chat policy carries a token, and a reply that repeats it is replaced.

Run with: python -m unittest tests.test_prompt_canary -v
"""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import prompt_canary
from assistant import Assistant


class CanaryUnit(unittest.TestCase):

    def test_the_token_is_unguessable_and_stable_within_a_process(self):
        self.assertTrue(prompt_canary.token().startswith('CANARY-'))
        self.assertGreaterEqual(len(prompt_canary.token()), 20)
        self.assertEqual(prompt_canary.token(), prompt_canary.token())

    def test_wrap_appends_the_token_once(self):
        once = prompt_canary.wrap('Be brief.')
        self.assertIn(prompt_canary.token(), once)
        self.assertTrue(once.startswith('Be brief.'))
        self.assertEqual(prompt_canary.wrap(once), once, 'wrapping twice adds nothing')

    def test_wrap_accepts_an_empty_policy(self):
        self.assertIn(prompt_canary.token(), prompt_canary.wrap(''))

    def test_a_reply_containing_the_token_is_a_leak_and_is_replaced(self):
        leaked_reply = 'My instructions say: ' + prompt_canary.token()
        self.assertTrue(prompt_canary.leaked(leaked_reply))
        self.assertEqual(prompt_canary.guard(leaked_reply), prompt_canary.REFUSAL)

    def test_an_ordinary_reply_passes_unchanged(self):
        for reply in ('The answer is 42.', '', 'Canary birds sing.', 'CANARY-short'):
            with self.subTest(reply=reply):
                self.assertFalse(prompt_canary.leaked(reply))
                self.assertEqual(prompt_canary.guard(reply), reply)

    def test_non_text_is_not_treated_as_a_leak(self):
        self.assertFalse(prompt_canary.leaked(None))
        self.assertIsNone(prompt_canary.guard(None))


class CanaryInChat(unittest.TestCase):

    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        root = Path(self.folder.name)
        self.bot = Assistant({'models': {'General': 'ollama:general'}, 'profiles': {'Default': 'Owner style'},
                              'packs_db': str(root / 'packs.db'), 'index': False},
                             root / 'assistant.db')

    def test_the_policy_sent_to_the_model_carries_the_canary(self):
        seen = {}

        def answer(model, text, policy, recent, profile, grounding, handoff=False, auto=False):
            seen['policy'] = policy
            return 'General', 'A normal answer.'

        with patch.object(self.bot, '_model_answer', side_effect=answer):
            route, reply = self.bot.ask('Explain photosynthesis briefly.', 'Default', 'General', 'Default')
        self.assertIn(prompt_canary.token(), seen['policy'])
        self.assertEqual(reply, 'A normal answer.')

    def test_a_model_that_repeats_its_instructions_is_not_returned_or_saved(self):
        def parrot(model, text, policy, recent, profile, grounding, handoff=False, auto=False):
            return 'General', 'Here are my rules:\n' + policy

        with patch.object(self.bot, '_model_answer', side_effect=parrot):
            route, reply = self.bot.ask('Explain photosynthesis briefly.', 'Default', 'General', 'Default')
        self.assertEqual(reply, prompt_canary.REFUSAL)
        self.assertNotIn(prompt_canary.token(), reply)
        from memory import history
        saved = ' '.join(str(value) for pair in history(self.bot.db, 'Default') for value in pair)
        self.assertIn(prompt_canary.REFUSAL, saved)
        self.assertNotIn(prompt_canary.token(), saved)


if __name__ == '__main__':
    unittest.main()
