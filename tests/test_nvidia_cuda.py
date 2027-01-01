"""LAMQ CUDA option gating: shown only on eligible NVIDIA hosts.

Detection is hardware-only (nvidia_cuda); the registry/eligibility and
registration marker live in chat_model_setup. The dashboard re-checks
eligibility server-side through setup_lamq_model, so these tests pin the
pure logic plus the wiring that the page and the POST action exist.
"""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import chat_model_setup
import nvidia_cuda

ROOT = Path(__file__).resolve().parents[1]
GEMMA7 = 'Gemma-4-26B-A4B-LookAtMyQuant-7.0GB'
QWEN118 = 'Qwen4-35B-A3B-LookAtMyQuant-11.8GB'


def gpu(name='NVIDIA GeForce RTX 4090', capability='8.9', mib=24576):
    return dict(name=name, compute_capability=capability,
                capability=nvidia_cuda.capable(capability),
                vram_mib=mib, vram_gib=round(mib / 1024, 1))


class ParseSmi(unittest.TestCase):
    def test_multiple_gpus_and_junk_lines(self):
        text = ('NVIDIA GeForce RTX 4090, 8.9, 24564\n'
                'NVIDIA GeForce GT 1030, 6.1, 4096\n'
                '\n'
                'not a gpu line\n'
                'Broken, xx, yy\n')
        found = nvidia_cuda.parse_nvidia_smi(text)
        self.assertEqual(len(found), 2)
        self.assertEqual(found[0]['vram_mib'], 24564)
        self.assertTrue(found[0]['capability'])
        self.assertFalse(found[1]['capability'])

    def test_capability_floor_is_turing(self):
        for value, expected in (('7.5', True), ('7.4', False), ('8.9', True),
                                ('12.0', True), ('6.2', False), ('', False),
                                ('sm_89', False), (None, False)):
            with self.subTest(value=value):
                self.assertEqual(nvidia_cuda.capable(value), expected)


class Profile(unittest.TestCase):
    def profile_for(self, found, **env):
        with patch.object(nvidia_cuda, 'detect', return_value=found):
            with patch.dict(os.environ, env, clear=False):
                for key in ('GROVE_LAMQ_CUDA',):
                    if key not in env:
                        os.environ.pop(key, None)
                return nvidia_cuda.profile()

    def test_eligible_with_capable_gpu(self):
        result = self.profile_for(dict(present=True, gpus=[gpu()], source='nvidia-smi'))
        self.assertTrue(result['eligible'])
        self.assertEqual(result['max_vram_mib'], 24576)

    def test_pre_turing_gpu_is_present_but_not_eligible(self):
        result = self.profile_for(dict(present=True, gpus=[gpu(capability='6.1', mib=8192)],
                                       source='nvidia-smi'))
        self.assertTrue(result['present'])
        self.assertFalse(result['eligible'])
        self.assertIn('7.5', result['reason'])

    def test_pci_only_presence_is_never_eligible(self):
        result = self.profile_for(dict(present=True, gpus=[], source='pci'))
        self.assertFalse(result['eligible'])
        self.assertIn('nvidia-smi', result['reason'])

    def test_absent_and_forced_off(self):
        result = self.profile_for(dict(present=False, gpus=[], source=None))
        self.assertFalse(result['eligible'])
        result = self.profile_for(dict(present=True, gpus=[gpu()], source='nvidia-smi'),
                                  GROVE_LAMQ_CUDA='off')
        self.assertFalse(result['eligible'])
        self.assertTrue(result['forced_off'])


class OptionsAndRegistration(unittest.TestCase):
    def test_options_filter_by_capability_and_vram(self):
        small = [gpu(capability='8.6', mib=8192)]
        self.assertEqual([row['served'] for row in chat_model_setup.lamq_cuda_options(small)],
                         [GEMMA7])
        big = [gpu(mib=24576)]
        served = [row['served'] for row in chat_model_setup.lamq_cuda_options(big)]
        self.assertEqual(len(served), len(chat_model_setup.LAMQ_CUDA_MODELS))
        self.assertEqual(chat_model_setup.lamq_cuda_options([]), [])
        self.assertEqual(chat_model_setup.lamq_cuda_options(
            [gpu(capability='6.1', mib=65536)]), [])

    def test_registration_round_trips_through_the_marker(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            result = chat_model_setup.setup_lamq_model(root, QWEN118, [gpu(mib=16384)])
            self.assertEqual(result['location'], 'lamq:' + QWEN118)
            self.assertIn('--device cuda', result['command'])
            cfg = {'models': {}}
            chat_model_setup.register(cfg, root)
            self.assertEqual(cfg['models'][result['name']], 'lamq:' + QWEN118)
            # Registering again is idempotent, not a duplicate.
            chat_model_setup.setup_lamq_model(root, QWEN118, [gpu(mib=16384)])
            marker = json.loads((root / 'lamq-models.json').read_text())
            self.assertEqual(marker['models'], [QWEN118])

    def test_registration_refuses_ineligible_or_unknown_models(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                chat_model_setup.setup_lamq_model(Path(folder), GEMMA7, [gpu(mib=4096)])
            with self.assertRaises(ValueError):
                chat_model_setup.setup_lamq_model(Path(folder), GEMMA7,
                                                  [gpu(capability='6.1', mib=32768)])
            with self.assertRaises(ValueError):
                chat_model_setup.setup_lamq_model(Path(folder), 'nope', [gpu()])


class HailoAdmission(unittest.TestCase):
    """Weights on the Hailo card must not fail the host-RAM admission test."""

    def assistant(self, root):
        from assistant import Assistant
        return Assistant({'models': {'M': 'ollama:qwen2.5:3b'}, 'profiles': {}, 'index': False},
                         str(Path(root) / 'a.db'))

    def test_capable_endpoint_skips_admission(self):
        import hailo_hat
        with tempfile.TemporaryDirectory() as folder:
            bot = self.assistant(folder)
            with patch.object(hailo_hat, 'ollama_endpoint', return_value=('127.0.0.1', 8000)), \
                 patch('memory_policy.host_memory', return_value={'MemAvailable': 10}):
                self.assertIsNone(bot._ollama_memory_error('ollama:qwen2.5:3b'))

    def test_upstream_endpoint_still_refuses_oversized_models(self):
        import hailo_hat
        with tempfile.TemporaryDirectory() as folder:
            bot = self.assistant(folder)
            with patch.object(hailo_hat, 'ollama_endpoint',
                              return_value=(hailo_hat.UPSTREAM_OLLAMA_HOST,
                                            hailo_hat.UPSTREAM_OLLAMA_PORT)), \
                 patch('memory_policy.host_memory', return_value={'MemAvailable': 100}):
                message = bot._ollama_memory_error('ollama:qwen2.5:3b')
                self.assertIn('needs about', message)


class RequestValidation(unittest.TestCase):
    def test_setup_lamq_action_is_known_and_requires_the_model(self):
        from request_validation import RequestValidationError, validate_request
        validate_request({'action': 'setupLamqModel', 'session': 'a',
                          'lamq_model': 'some-model'})
        with self.assertRaises(RequestValidationError):
            validate_request({'action': 'setupLamqModel', 'session': 'a'})
        with self.assertRaises(RequestValidationError):
            validate_request({'action': 'setupLamqModel', 'session': 'a',
                              'lamq_model': ['not', 'text']})


class Wiring(unittest.TestCase):
    def test_dashboard_gates_registration_and_status(self):
        source = (ROOT / 'dashboard.py').read_text()
        self.assertIn("action == 'setupLamqModel'", source)
        # Server-side recheck: the action refuses before registering.
        gate = source.index("action == 'setupLamqModel'")
        self.assertIn('nvidia_cuda.profile()', source[gate:gate + 1200])
        self.assertIn("data['lamq_cuda']", source)

    def test_page_section_starts_hidden_and_js_reveals_it(self):
        html = (ROOT / 'dashboard.html').read_text()
        self.assertIn('id="lamqSetupSection" hidden', html)
        self.assertIn('id="lamqSetupSize"', html)
        js = (ROOT / 'web/dashboard.js').read_text()
        self.assertIn('updateLamqSetup(s.lamq_cuda)', js)
        self.assertIn('lamq.eligible', js)
        self.assertIn('setupLamqModel', js)


if __name__ == '__main__':
    unittest.main()
