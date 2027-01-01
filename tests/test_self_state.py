"""Persistent self-state tests: recovery, commitments, chat carry-forward."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import self_state


class SelfStateStore(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)

    def test_save_load_round_trip_and_backup(self):
        state = self_state.load(self.root)
        state['identity'] = 'Custom Grove identity.'
        self.assertIsNotNone(self_state.save(self.root, state))
        path = self.root / 'improvement' / 'self.json'
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self_state.load(self.root)['identity'], 'Custom Grove identity.')
        again = self_state.load(self.root)
        again['identity'] = 'Second identity.'
        self_state.save(self.root, again)
        self.assertTrue((self.root / 'improvement' / 'self.json.bak').is_file())
        backup = json.loads((self.root / 'improvement' / 'self.json.bak').read_text())
        self.assertEqual(backup['identity'], 'Custom Grove identity.')

    def test_corrupt_primary_recovers_from_backup(self):
        state = self_state.load(self.root)
        state['identity'] = 'Recoverable identity.'
        self_state.save(self.root, state)
        self_state.save(self.root, self_state.load(self.root))  # populate .bak
        (self.root / 'improvement' / 'self.json').write_text('not json{{{')
        self.assertEqual(self_state.load(self.root)['identity'], 'Recoverable identity.')

    def test_both_corrupt_quarantines_and_seeds_default(self):
        self_state.save(self.root, self_state.load(self.root))
        (self.root / 'improvement' / 'self.json').write_text('broken')
        (self.root / 'improvement' / 'self.json.bak').write_text('also broken')
        loaded = self_state.load(self.root)
        self.assertEqual(loaded['identity'], self_state.DEFAULT_IDENTITY)
        quarantined = list((self.root / 'improvement').glob('*.corrupt-*'))
        self.assertEqual(len(quarantined), 2)

    def test_missing_state_loads_default_without_writing(self):
        loaded = self_state.load(self.root)
        self.assertEqual(loaded['commitments'], [])
        self.assertFalse(self_state.public(self.root)['exists'])

    def test_commitments_lifecycle_and_preamble(self):
        item = self_state.add_commitment(self.root, 'Finish the handover notes')
        self.assertIsNotNone(item)
        self.assertEqual(self_state.add_commitment(self.root, 'Finish the handover notes')['id'], item['id'],
                         'duplicate open commitments are deduped')
        preamble = self_state.chat_preamble(self.root)
        self.assertIn('Finish the handover notes', preamble)
        self.assertLessEqual(len(preamble), 4000)
        self_state.resolve_commitment(self.root, item['id'], 'kept')
        self.assertNotIn('Finish the handover notes', self_state.chat_preamble(self.root))
        self.assertEqual(self_state.public(self.root)['commitments_open'], 0)

    def test_preamble_includes_dispositions_threads_episodes_bounded(self):
        state = self_state.load(self.root)
        state['dispositions'] = [dict(key='k%d' % i, text='pattern %d' % i,
                                      at='2027-01-0%dT00:00:00+00:00' % (i + 1), hits=3) for i in range(10)]
        state['threads'] = [dict(key='t', text='open loop here', at='2027-01-01T00:00:00+00:00')]
        state['episodes'] = [dict(key='e', text='experiment e1: completed', at='2027-01-01T00:00:00+00:00')]
        self_state.save(self.root, state)
        preamble = self_state.chat_preamble(self.root, budget=900)
        self.assertLessEqual(len(preamble), 900)
        self.assertIn('[Carried self-state', self_state.chat_preamble(self.root))

    def test_kill_switch(self):
        with patch.dict(os.environ, {'GROVE_SELF_STATE': 'off'}):
            self.assertFalse(self_state.enabled())
            self.assertEqual(self_state.chat_preamble(self.root), '')


class ChatInjection(unittest.TestCase):
    def test_ask_injects_carried_self_context(self):
        from assistant import Assistant
        with TemporaryDirectory() as folder:
            root = Path(folder)
            self_state.add_commitment(root, 'Ship the backup feature')
            cfg = dict(models={'M': 'ollama:fake'}, profiles={'Default': 'Be helpful.'}, knowledge={})
            bot = Assistant(cfg, str(root / 'assistant.db'))
            bot.routing_root = lambda: root
            bot._model_answer = Mock(return_value=('route', 'answer'))
            route, answer = bot._ask('hello there friend', 's1', 'M', 'Default')
            self.assertEqual(answer, 'answer')
            call = bot._model_answer.call_args
            policy = call.kwargs.get('policy') or call.args[2]
            self.assertIn('[Carried self-state', policy)
            self.assertIn('Ship the backup feature', policy)
            bot.release_engine()


if __name__ == '__main__':
    unittest.main()
