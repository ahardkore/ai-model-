"""Background summarizer tests: resolution, digest artifacts, fail-silent paths.

The model is always faked; no Ollama server is contacted.
"""
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import consolidation
import inbox
import self_state
import subconscious

NOW = 1800000000.0  # 2027-01-15
DAY = datetime.fromtimestamp(NOW, timezone.utc).date().isoformat()
QWEN = 'huihui_ai/qwen2.5-abliterate:1.5b'
LLAMA = 'huihui_ai/llama3.2-abliterate:1b'


def _write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content if isinstance(content, str) else json.dumps(content))


class SubconsciousBase(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self._saved_env = {k: os.environ.get(k) for k in (
            'GROVE_SUBCONSCIOUS', 'GROVE_SUBCONSCIOUS_MODEL')}
        for key in self._saved_env:
            os.environ.pop(key, None)
        self.addCleanup(self._restore_env)

    def _restore_env(self):
        for key, value in self._saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def _register(self, *keys):
        _write(self.root / 'chat-model.json', dict(models=list(keys)))

    def _facts(self):
        state = self_state.load(self.root)
        state['threads'] = [dict(key='exp-e1', text='Review proposed change from experiment e1: parser',
                                 at='2027-01-15T00:00:00+00:00')]
        self_state.save(self.root, state)
        inbox.post(self.root, 'attention', 'Runner missing on worker pi-2', 'needs setup',
                   key='runner-pi2')


class ResolveTests(SubconsciousBase):
    def test_nothing_installed_is_not_configured(self):
        choice = subconscious.resolve(self.root)
        self.assertTrue(choice['enabled'])
        self.assertEqual(choice['tag'], '')
        fake = Mock(return_value='unused')
        result = subconscious.summarize(self.root, NOW, complete=fake)
        self.assertEqual(result['status'], 'not_configured')
        fake.assert_not_called()

    def test_auto_detect_prefers_qwen_then_llama(self):
        self._register('llama32_abliterate_1b')
        self.assertEqual(subconscious.resolve(self.root)['tag'], LLAMA)
        self._register('qwen25_abliterate_1_5b', 'llama32_abliterate_1b')
        choice = subconscious.resolve(self.root)
        self.assertEqual((choice['tag'], choice['source']), (QWEN, 'installed'))
        self.assertEqual([m['tag'] for m in subconscious.available_models(self.root)],
                         [QWEN, LLAMA])

    def test_env_model_wins_over_installed_and_dashboard(self):
        self._register('qwen25_abliterate_1_5b', 'llama32_abliterate_1b')
        subconscious.set_model(self.root, QWEN)
        with patch.dict(os.environ, {'GROVE_SUBCONSCIOUS_MODEL': 'ollama:' + LLAMA}):
            choice = subconscious.resolve(self.root)
        self.assertEqual((choice['tag'], choice['source']), (LLAMA, 'env'))

    def test_env_off_disables_everything(self):
        self._register('qwen25_abliterate_1_5b')
        self._facts()
        with patch.dict(os.environ, {'GROVE_SUBCONSCIOUS': 'off'}):
            self.assertFalse(subconscious.resolve(self.root)['enabled'])
            fake = Mock(return_value='unused')
            result = subconscious.summarize(self.root, NOW, complete=fake)
        self.assertEqual(result['status'], 'disabled')
        fake.assert_not_called()

    def test_invalid_env_tag_falls_through(self):
        self._register('llama32_abliterate_1b')
        with patch.dict(os.environ, {'GROVE_SUBCONSCIOUS_MODEL': 'bad tag; rm -rf /'}):
            self.assertEqual(subconscious.resolve(self.root)['tag'], LLAMA)


class SetModelTests(SubconsciousBase):
    def test_set_clear_off_cycle(self):
        self._register('qwen25_abliterate_1_5b', 'llama32_abliterate_1b')
        status = subconscious.set_model(self.root, LLAMA)
        self.assertEqual((status['tag'], status['source']), (LLAMA, 'dashboard'))
        status = subconscious.set_model(self.root, 'auto')
        self.assertEqual((status['tag'], status['source']), (QWEN, 'installed'))
        status = subconscious.set_model(self.root, 'off')
        self.assertFalse(status['enabled'])
        self.assertEqual(status['tag'], '')
        status = subconscious.set_model(self.root, '')
        self.assertTrue(status['enabled'])
        self.assertEqual(status['tag'], QWEN)

    def test_uninstalled_or_garbage_choice_rejected(self):
        self._register('qwen25_abliterate_1_5b')
        with self.assertRaises(ValueError):
            subconscious.set_model(self.root, 'huihui_ai/gemma3-abliterate:1b')
        with self.assertRaises(ValueError):
            subconscious.set_model(self.root, 'x; rm -rf /')
        status = subconscious.public_status(self.root)
        self.assertEqual([m['tag'] for m in status['available']], [QWEN])
        self.assertEqual(status['last_status'], '')


class SummarizeTests(SubconsciousBase):
    def setUp(self):
        super().setUp()
        self._register('qwen25_abliterate_1_5b')
        self._facts()

    def test_digest_ok_writes_episode_and_inbox(self):
        seen = {}

        def fake(tag, prompt):
            seen['tag'], seen['prompt'] = tag, prompt
            return 'Digest: Two threads need review.\nOne failure pattern repeats.'

        with patch('subconscious._memory_ok', return_value=True):
            result = subconscious.summarize(self.root, NOW, complete=fake)
        self.assertEqual(result['status'], 'ok')
        self.assertEqual(seen['tag'], QWEN)
        self.assertIn('Review proposed change from experiment e1', seen['prompt'])
        self.assertIn('Runner missing on worker pi-2', seen['prompt'])
        self.assertEqual(result['digest'],
                         'Two threads need review. One failure pattern repeats.')
        key = 'digest-' + DAY
        episodes = {e['key']: e['text'] for e in self_state.load(self.root)['episodes']}
        self.assertEqual(episodes[key], result['digest'])
        digests = [i for i in inbox.load(self.root) if i.get('kind') == 'digest']
        self.assertEqual(len(digests), 1)
        self.assertEqual(digests[0]['key'], key)
        self.assertEqual(digests[0]['detail'], result['digest'])
        meta = self_state.load(self.root)['meta']
        self.assertEqual(meta['subconscious_status'], 'ok')
        self.assertTrue(meta['subconscious_fingerprint'])

    def test_unchanged_inputs_skip_model_until_facts_change(self):
        fake = Mock(return_value='Steady state holds.')
        with patch('subconscious._memory_ok', return_value=True):
            first = subconscious.summarize(self.root, NOW, complete=fake)
            second = subconscious.summarize(self.root, NOW + 3600, complete=fake)
            self.assertEqual(first['status'], 'ok')
            self.assertEqual(second['status'], 'unchanged')
            self.assertEqual(fake.call_count, 1)
            inbox.post(self.root, 'goal', 'New intrinsic goal: check thermals', key='g1')
            third = subconscious.summarize(self.root, NOW + 7200, complete=fake)
        self.assertEqual(third['status'], 'ok')
        self.assertEqual(fake.call_count, 2)

    def test_prior_digest_is_not_fed_back_as_input(self):
        prompts = []

        def fake(tag, prompt):
            prompts.append(prompt)
            return 'Unique digest phrase zebra.'

        with patch('subconscious._memory_ok', return_value=True):
            subconscious.summarize(self.root, NOW, complete=fake)
            inbox.post(self.root, 'attention', 'Disk nearly full', key='disk')
            second = subconscious.summarize(self.root, NOW + 3600, complete=fake)
        self.assertEqual(second['status'], 'ok')
        self.assertNotIn('Unique digest phrase zebra', prompts[1])
        self.assertNotIn('Background digest from the small-model summarizer', prompts[1])
        self.assertIn('Disk nearly full', prompts[1])

    def test_model_error_is_fail_silent_and_retryable(self):
        with patch('subconscious._memory_ok', return_value=True):
            result = subconscious.summarize(
                self.root, NOW, complete=Mock(side_effect=RuntimeError('ollama down')))
        self.assertEqual(result['status'], 'error')
        state = self_state.load(self.root)
        self.assertEqual(state['meta']['subconscious_status'], 'error')
        self.assertNotIn('subconscious_fingerprint', state['meta'])
        self.assertFalse([e for e in state['episodes']
                          if e['key'].startswith('digest-')])
        self.assertFalse([i for i in inbox.load(self.root) if i.get('kind') == 'digest'])
        with patch('subconscious._memory_ok', return_value=True):
            retry = subconscious.summarize(
                self.root, NOW + 60, complete=Mock(return_value='Recovered digest.'))
        self.assertEqual(retry['status'], 'ok')

    def test_empty_output_counts_as_error(self):
        with patch('subconscious._memory_ok', return_value=True):
            result = subconscious.summarize(
                self.root, NOW, complete=Mock(return_value='   \n  '))
        self.assertEqual(result['status'], 'error')
        self.assertFalse([i for i in inbox.load(self.root) if i.get('kind') == 'digest'])

    def test_memory_shortage_skips_model(self):
        fake = Mock(return_value='never used')
        with patch('subconscious._memory_ok', return_value=False):
            result = subconscious.summarize(self.root, NOW, complete=fake)
        self.assertEqual(result['status'], 'memory')
        fake.assert_not_called()
        self.assertEqual(self_state.load(self.root)['meta']['subconscious_status'], 'memory')

    def test_nothing_to_summarize_skips_model(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            _write(root / 'chat-model.json', dict(models=['qwen25_abliterate_1_5b']))
            fake = Mock(return_value='never used')
            result = subconscious.summarize(root, NOW, complete=fake)
        self.assertEqual(result['status'], 'nothing_to_summarize')
        fake.assert_not_called()

    def test_dashboard_off_skips_model(self):
        subconscious.set_model(self.root, 'off')
        fake = Mock(return_value='never used')
        result = subconscious.summarize(self.root, NOW, complete=fake)
        self.assertEqual(result['status'], 'disabled')
        fake.assert_not_called()


class CrystalliseTests(SubconsciousBase):
    def setUp(self):
        super().setUp()
        self._register('qwen25_abliterate_1_5b')
        self._facts()

    def _episodes(self, *texts):
        state = self_state.load(self.root)
        state['episodes'] = [dict(key='e%d' % i, text=text,
                                  at='2027-01-15T00:00:00+00:00')
                             for i, text in enumerate(texts, 1)]
        self_state.save(self.root, state)

    def test_crystallise_ok_stores_provenance_disposition(self):
        self._episodes('e1: completed on 2027-01-14', 'e2: completed on 2027-01-15')
        seen = {}

        def fake(tag, prompt):
            seen['tag'], seen['prompt'] = tag, prompt
            return 'PATTERN: Idle runs stall waiting for a test runner setup.'

        with patch('subconscious._memory_ok', return_value=True):
            result = subconscious.crystallise(self.root, NOW, complete=fake)
        self.assertEqual(result['status'], 'ok')
        self.assertEqual(result['added'], 1)
        self.assertEqual(seen['tag'], QWEN)
        self.assertIn('e1: completed on 2027-01-14', seen['prompt'])
        dispositions = self_state.load(self.root)['dispositions']
        model = [d for d in dispositions if d['key'].startswith('pattern-model:')]
        self.assertEqual(len(model), 1)
        self.assertTrue(model[0]['text'].startswith(
            'Model-crystallised pattern (small-model review, unverified): '))
        self.assertIn('stall waiting for a test runner', model[0]['text'])
        self.assertEqual(model[0]['hits'], 1)
        meta = self_state.load(self.root)['meta']
        self.assertEqual(meta['subconscious_crystallise_status'], 'ok')
        self.assertTrue(meta['subconscious_crystallise_fingerprint'])

    def test_crystallise_unchanged_then_new_facts(self):
        self._episodes('e1: completed on 2027-01-14', 'e2: completed on 2027-01-15')
        fake = Mock(return_value='PATTERN: Idle runs stall waiting for a test runner setup.')
        with patch('subconscious._memory_ok', return_value=True):
            first = subconscious.crystallise(self.root, NOW, complete=fake)
            second = subconscious.crystallise(self.root, NOW + 3600, complete=fake)
            self.assertEqual(first['status'], 'ok')
            self.assertEqual(second['status'], 'unchanged')
            self.assertEqual(fake.call_count, 1)
            self._episodes('e1: completed on 2027-01-14', 'e2: failed on 2027-01-15',
                           'e3: failed on 2027-01-16')
            third = subconscious.crystallise(self.root, NOW + 7200, complete=fake)
        self.assertEqual(third['status'], 'none', 'valid reply, but its only pattern dedupes')
        self.assertEqual(fake.call_count, 2)
        self.assertEqual(third['added'], 0, 'same pattern text dedupes against stored disposition')

    def test_crystallise_none_is_stored_not_repeated(self):
        self._episodes('e1: completed on 2027-01-14', 'e2: completed on 2027-01-15')
        fake = Mock(return_value='NONE')
        with patch('subconscious._memory_ok', return_value=True):
            result = subconscious.crystallise(self.root, NOW, complete=fake)
            again = subconscious.crystallise(self.root, NOW + 60, complete=fake)
        self.assertEqual(result['status'], 'none')
        self.assertEqual(again['status'], 'unchanged')
        self.assertEqual(fake.call_count, 1)
        self.assertFalse([d for d in self_state.load(self.root)['dispositions']
                          if d['key'].startswith('pattern-model:')])

    def test_crystallise_dedupes_against_deterministic_pattern(self):
        self._episodes('e1: completed on 2027-01-14', 'e2: completed on 2027-01-15')
        state = self_state.load(self.root)
        state['dispositions'] = [dict(
            key='pattern:completed',
            text='Crystallised pattern: experiments often end as completed in recent runs',
            at='2027-01-15T00:00:00+00:00', hits=3)]
        self_state.save(self.root, state)
        fake = Mock(return_value='PATTERN: experiments often end as completed in recent runs')
        with patch('subconscious._memory_ok', return_value=True):
            result = subconscious.crystallise(self.root, NOW, complete=fake)
        self.assertEqual(result['status'], 'none')
        self.assertEqual(result['added'], 0)

    def test_crystallise_parse_robustness_caps_at_two(self):
        self._episodes('e1: completed on 2027-01-14', 'e2: interrupted on 2027-01-15')
        fake = Mock(return_value=(
            'Here you go:\n'
            '- PATTERN: First recurring theme across the recent runs indeed.\n'
            '2) Second theme also recurring across multiple items here.\n'
            'PATTERN: Third theme should be refused by the two-pattern cap.'))
        with patch('subconscious._memory_ok', return_value=True):
            result = subconscious.crystallise(self.root, NOW, complete=fake)
        self.assertEqual(result['added'], 2)
        self.assertTrue(result['patterns'][0].startswith('First recurring theme'))
        self.assertTrue(result['patterns'][1].startswith('Second theme'))

    def test_crystallise_error_and_memory_are_fail_silent(self):
        self._episodes('e1: completed on 2027-01-14', 'e2: completed on 2027-01-15')
        with patch('subconscious._memory_ok', return_value=True):
            errored = subconscious.crystallise(
                self.root, NOW, complete=Mock(side_effect=RuntimeError('down')))
        self.assertEqual(errored['status'], 'error')
        state = self_state.load(self.root)
        self.assertEqual(state['meta']['subconscious_crystallise_status'], 'error')
        self.assertNotIn('subconscious_crystallise_fingerprint', state['meta'])
        fake = Mock(return_value='PATTERN: never reached because memory is short here.')
        with patch('subconscious._memory_ok', return_value=False):
            skipped = subconscious.crystallise(self.root, NOW + 60, complete=fake)
        self.assertEqual(skipped['status'], 'memory')
        fake.assert_not_called()

    def test_crystallise_saturates_after_limit(self):
        self._episodes('e1: completed on 2027-01-14', 'e2: completed on 2027-01-15')
        state = self_state.load(self.root)
        state['dispositions'] = [dict(key='pattern-model:k%d' % i,
                                      text='Model-crystallised pattern (small-model review, unverified): theme number %d here.' % i,
                                      at='2027-01-15T00:00:00+00:00', hits=1)
                                 for i in range(6)]
        self_state.save(self.root, state)
        fake = Mock(return_value='PATTERN: should never be requested at saturation.')
        result = subconscious.crystallise(self.root, NOW, complete=fake)
        self.assertEqual(result['status'], 'saturated')
        fake.assert_not_called()


class ConsolidationIntegrationTests(SubconsciousBase):
    def test_maintain_now_runs_digest_when_model_installed(self):
        self._register('qwen25_abliterate_1_5b')
        _write(self.root / 'improvement' / 'latest.json', dict(
            state='awaiting_review', changed=True, experiment_id='exp-5',
            goal='Speed up the parser', day=DAY))
        state = self_state.load(self.root)
        state['episodes'] = [dict(key='e1', text='e1: completed on 2027-01-14',
                                  at='2027-01-14T00:00:00+00:00'),
                             dict(key='e2', text='e2: completed on 2027-01-15',
                                  at='2027-01-15T00:00:00+00:00')]
        self_state.save(self.root, state)
        calls = []

        def fake(tag, prompt, policy=None):
            calls.append(tag)
            if policy and 'crystalliser' in policy:
                return 'PATTERN: Reviews repeatedly stall waiting for test evidence.'
            return 'One change awaits review.'

        with patch('subconscious._default_complete', fake), \
                patch('subconscious._memory_ok', return_value=True):
            result = consolidation.maintain_now(self.root, NOW)
        self.assertEqual(result['subconscious']['status'], 'ok')
        self.assertEqual(result['subconscious']['tag'], QWEN)
        self.assertEqual(result['subconscious_crystallise']['status'], 'ok')
        self.assertEqual(result['subconscious_crystallise']['added'], 1)
        self.assertEqual(len(calls), 2, 'crystallise runs alongside the digest')
        self.assertTrue(any(d['key'].startswith('pattern-model:')
                            for d in self_state.load(self.root)['dispositions']))
        keys = [e['key'] for e in self_state.load(self.root)['episodes']]
        self.assertIn('digest-' + DAY, keys)

    def test_maintain_now_without_model_keeps_deterministic_result(self):
        _write(self.root / 'improvement' / 'latest.json', dict(
            state='awaiting_review', changed=True, experiment_id='exp-5',
            goal='Speed up the parser', day=DAY))
        fake = Mock(return_value='should not run')
        with patch('subconscious._default_complete', fake):
            result = consolidation.maintain_now(self.root, NOW)
        self.assertEqual(result['subconscious']['status'], 'not_configured')
        self.assertEqual(result['subconscious_crystallise']['status'], 'not_configured')
        fake.assert_not_called()
        self.assertEqual(result['summary']['threads'], 1)


if __name__ == '__main__':
    unittest.main()
