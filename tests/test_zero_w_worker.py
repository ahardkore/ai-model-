"""Native (.grove) cluster worker for a Pi Zero W: resolution, inference, setup."""
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cluster_setup import setup_worker, native_problem, WORKER_FILES
from cluster_worker import Worker
from worker_native import NativeInference, available, default_tag, resolve
import worker_preflight

ROOT = Path(__file__).resolve().parents[1]


class FakeEngine:
    def __init__(self, path, count, executable=None, timeout=None):
        self.path, self.count, self.timeout = path, count, timeout
        self.chat, self.byte, self.chars = True, False, []
        self.closed = False
        self.calls = []
        self.fail = False

    def generate(self, prompt, length):
        self.calls.append((prompt, length))
        if self.fail:
            self.closed = True
            raise RuntimeError('decoder died')
        return prompt + 'hello there\nsecond line'

    def close(self):
        self.closed = True


class Factory:
    def __init__(self):
        self.made = []

    def __call__(self, path, count=64, executable=None, timeout=None):
        engine = FakeEngine(path, count, executable, timeout)
        self.made.append(engine)
        return engine


class ModelFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.models = Path(self.tmp.name)
        for name in ('Grove-Micro-v0.4', 'Grove-Lite-Q4-v0.4'):
            (self.models / (name + '.grove')).write_bytes(b'x' * 16)

    def test_only_enrolled_grove_files_resolve(self):
        found = resolve(['Grove-Micro-v0.4'], self.models)
        self.assertEqual(found, {'Grove-Micro-v0.4': self.models / 'Grove-Micro-v0.4.grove'})
        for bad in ('../escape', 'missing', 'a/b', '', 7):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                resolve([bad], self.models)
        with self.assertRaises(ValueError):
            resolve([], self.models)

    def test_default_prefers_the_small_known_models(self):
        self.assertEqual(default_tag(available(self.models)), 'Grove-Lite-Q4-v0.4')
        self.assertEqual(default_tag([]), '')


class NativeCallable(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'Grove-Micro-v0.4.grove'
        self.path.write_bytes(b'x')
        self.factory = Factory()
        self.inference = NativeInference({'Grove-Micro-v0.4': self.path}, factory=self.factory)

    def test_chat_model_gets_the_dialogue_prompt_and_first_line_only(self):
        answer = self.inference('Grove-Micro-v0.4', 'Hi', 'policy', [('a', 'b')], 4096)
        self.assertEqual(answer, 'hello there')
        engine = self.factory.made[0]
        self.assertEqual(engine.count, 64)
        self.assertIn('Hi', engine.calls[0][0])
        self.assertIn('policy', engine.calls[0][0])

    def test_unenrolled_tag_and_bad_budget_are_refused_before_loading(self):
        with self.assertRaises(ValueError):
            self.inference('Other', 'Hi', 'p', [], None)
        with self.assertRaises(ValueError):
            self.inference('Grove-Micro-v0.4', 'Hi', 'p', [], 4096, max_tokens=0)
        self.assertEqual(self.factory.made, [])

    def test_engine_is_reused_then_reloaded_when_budget_changes(self):
        self.inference('Grove-Micro-v0.4', 'Hi', 'p', [], None)
        self.inference('Grove-Micro-v0.4', 'Again', 'p', [], None)
        self.assertEqual(len(self.factory.made), 1)
        self.inference('Grove-Micro-v0.4', 'Longer', 'p', [], 4096, max_tokens=128)
        self.assertEqual(len(self.factory.made), 2)
        self.assertTrue(self.factory.made[0].closed)

    def test_a_failed_decode_is_dropped_so_the_next_call_reloads(self):
        self.inference('Grove-Micro-v0.4', 'Hi', 'p', [], None)
        self.factory.made[0].fail = True
        with self.assertRaises(RuntimeError):
            self.inference('Grove-Micro-v0.4', 'Hi', 'p', [], None)
        self.assertEqual(self.inference('Grove-Micro-v0.4', 'Hi', 'p', [], None), 'hello there')
        self.assertEqual(len(self.factory.made), 2)


class InferenceOnlyWorker(unittest.TestCase):
    def test_test_jobs_are_refused_and_not_advertised(self):
        with TemporaryDirectory() as root:
            worker = Worker(root, ['Grove-Micro-v0.4'], inference=lambda *a, **k: 'x',
                            tests_enabled=False, backend='native')
            caps = worker.capabilities()
            self.assertEqual(caps['jobs'], ['inference'])
            self.assertFalse(caps['tests'])
            self.assertEqual(caps['runtime'], 'native')
            with self.assertRaises(ValueError):
                worker.execute({'kind': 'tests', 'files': {'a.py': 'x'}})

    def test_native_preflight_does_not_probe_ollama(self):
        with TemporaryDirectory() as root:
            with patch('http.client.HTTPConnection', side_effect=AssertionError('no Ollama probe')):
                report = worker_preflight.local(Path(root), ['Grove-Micro-v0.4'], None, 'native')
            self.assertEqual(report['installed_models'], ['Grove-Micro-v0.4'])
            self.assertTrue(report['models_ready'])
            self.assertIn('native-decoder', report['dependencies'])


@unittest.skipUnless(shutil.which('openssl'), 'OpenSSL is needed for enrollment certificates')
class NativeSetup(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / 'home'
        self.models = Path(self.tmp.name) / 'models'
        self.models.mkdir()
        (self.models / 'Grove-Micro-v0.4.grove').write_bytes(b'x' * 16)
        self.unit = self.home / '.config/systemd/user/grove-worker-pi-zero.service'

    def test_native_unit_is_inference_only_and_capped(self):
        join = setup_worker('pi-zero', '127.0.0.1', 8091, self.home, ['Grove-Micro-v0.4'], enable=False,
                            backend='native', models_dir=self.models)
        text = self.unit.read_text()
        self.assertIn('--backend', text)
        self.assertIn('native', text)
        self.assertIn('--no-tests', text)
        self.assertIn('GROVE_PROFILE=zero', text)
        self.assertIn('MemoryMax=384M', text)
        self.assertNotIn(json.loads(join.read_text())['token'], text)
        self.assertEqual(stat.S_IMODE(join.stat().st_mode), 0o600)

    def test_native_setup_refuses_docker_and_unknown_models_before_writing(self):
        with self.assertRaises(ValueError):
            setup_worker('pi-zero', '127.0.0.1', 8091, self.home, ['Grove-Micro-v0.4'], 'img:tag',
                         enable=False, backend='native', models_dir=self.models)
        with self.assertRaises(ValueError):
            setup_worker('pi-zero', '127.0.0.1', 8091, self.home, ['Nope'], enable=False,
                         backend='native', models_dir=self.models)
        self.assertFalse((self.home / '.config/grove/workers/pi-zero/join.json').exists())

    def test_ollama_setup_is_unchanged(self):
        setup_worker('pi-zero', '127.0.0.1', 8091, self.home, ['installed-model'], enable=False)
        text = self.unit.read_text()
        self.assertNotIn('--no-tests', text)
        self.assertNotIn('MemoryMax', text)

    def test_native_problem_explains_missing_decoder(self):
        with TemporaryDirectory() as empty:
            self.assertIn('install-zero-w.sh', native_problem(Path(empty)))

    def test_bundle_carries_the_native_modules(self):
        for name in ('worker.py', 'worker_native.py', 'dialogue.py'):
            self.assertIn(name, WORKER_FILES)
            self.assertTrue((ROOT / name).is_file())


@unittest.skipUnless(shutil.which('g++') and (ROOT / 'grove.cpp').is_file()
                     and (ROOT / 'native.cpp').is_file(), 'needs g++ and the native decoder source')
class RealDecoder(unittest.TestCase):
    """Build the actual decoder and run one real .grove model through the callable."""

    def test_real_model_round_trip(self):
        model = ROOT / 'models' / 'Grove-Nano-v0.4.grove'
        if not model.is_file():
            self.skipTest('bundled model is not present')
        with TemporaryDirectory() as tmp:
            binary = Path(tmp) / 'grove'
            subprocess.run(['g++', '-O2', '-std=c++17', str(ROOT / 'grove.cpp'), str(ROOT / 'native.cpp'),
                            '-o', str(binary)], check=True, timeout=600)
            inference = NativeInference({'Grove-Nano-v0.4': model}, executable=binary)
            try:
                answer = inference('Grove-Nano-v0.4', 'Hi', 'You are Grove.', [], None, max_tokens=16)
            finally:
                inference._drop()
            self.assertIsInstance(answer, str)
            self.assertTrue(answer)


class ZeroWWizard(unittest.TestCase):
    def test_declining_the_final_prompt_changes_nothing_on_a_zero_w(self):
        from cluster_setup import wizard
        answers = ['worker', 'pi-zero', 'pi-zero.local', 'Grove-Micro-v0.4', 'no']
        with patch('cluster_setup.native_problem', return_value=''), \
             patch('pi_zero.is_zero_w', return_value=True), \
             patch('builtins.input', side_effect=answers), patch('builtins.print'), \
             patch('cluster_setup.setup_worker') as setup:
            wizard()
        setup.assert_not_called()

    def test_guided_setup_passes_native_backend_when_confirmed(self):
        from cluster_setup import wizard
        answers = ['worker', 'pi-zero', 'pi-zero.local', 'Grove-Micro-v0.4', 'yes']
        with patch('cluster_setup.native_problem', return_value=''), \
             patch('pi_zero.is_zero_w', return_value=True), \
             patch('builtins.input', side_effect=answers), patch('builtins.print'), \
             patch('cluster_setup.setup_worker') as setup:
            wizard()
        args, kwargs = setup.call_args
        self.assertEqual(args[2], 8091)
        self.assertEqual(args[4], ['Grove-Micro-v0.4'])
        self.assertEqual(args[5], '')
        self.assertEqual(kwargs.get('backend'), 'native')

    def test_zero_w_without_a_built_decoder_stops_with_the_fix(self):
        from cluster_setup import wizard
        printed = []
        with patch('cluster_setup.native_problem', return_value='Run install-zero-w.sh'), \
             patch('pi_zero.is_zero_w', return_value=True), \
             patch('builtins.input', side_effect=['worker']), \
             patch('builtins.print', side_effect=lambda *a, **k: printed.append(' '.join(map(str, a)))), \
             patch('cluster_setup.setup_worker') as setup:
            wizard()
        setup.assert_not_called()
        self.assertTrue(any('install-zero-w.sh' in line for line in printed))


if __name__ == '__main__':
    unittest.main()
