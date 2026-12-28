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


class NativeLimits(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'Grove-Micro-v0.4.grove'
        self.path.write_bytes(b'x')

    def test_output_is_capped_and_the_decoder_timeout_beats_the_coordinator(self):
        from worker_native import MAX_OUTPUT, COORDINATOR_DEADLINE, DECODER_TIMEOUT
        factory = Factory()
        inference = NativeInference({'Grove-Micro-v0.4': self.path}, factory=factory)
        inference('Grove-Micro-v0.4', 'Hi', 'p', [], 4096, max_tokens=4096)
        self.assertEqual(factory.made[0].count, MAX_OUTPUT)
        self.assertLess(DECODER_TIMEOUT, COORDINATOR_DEADLINE)
        self.assertEqual(factory.made[0].timeout, DECODER_TIMEOUT)

    def test_idle_decoder_is_released_and_reloaded_on_demand(self):
        import time
        factory = Factory()
        inference = NativeInference({'Grove-Micro-v0.4': self.path}, factory=factory, idle_seconds=0.05)
        inference('Grove-Micro-v0.4', 'Hi', 'p', [], None)
        deadline = time.monotonic() + 3
        while inference.engine is not None and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertIsNone(inference.engine)
        self.assertTrue(factory.made[0].closed)
        self.assertEqual(inference('Grove-Micro-v0.4', 'Again', 'p', [], None), 'hello there')
        self.assertEqual(len(factory.made), 2)
        inference.close()

    def test_self_test_decodes_a_few_characters_and_closes(self):
        from worker_native import self_test
        made = []
        def factory(path, count=None, executable=None, timeout=None):
            engine = FakeEngine(path, count, executable, timeout)
            made.append(engine)
            return engine
        seconds = self_test(self.path, factory=factory)
        self.assertGreaterEqual(seconds, 0)
        self.assertEqual(made[0].count, 8)
        self.assertTrue(made[0].closed)

    def test_failed_jobs_are_journaled_by_error_class_without_prompt_text(self):
        import io
        from contextlib import redirect_stderr
        from worker_queue import WorkerQueue
        def explode(payload):
            raise ValueError('secret prompt text')
        with TemporaryDirectory() as root:
            queue = WorkerQueue(root, explode)
            try:
                log = io.StringIO()
                with redirect_stderr(log):
                    queue.submit('a' * 32, {'kind': 'inference'})
                    import time
                    deadline = time.monotonic() + 5
                    while queue.status('a' * 32).get('state') != 'failed' and time.monotonic() < deadline:
                        time.sleep(0.02)
                self.assertEqual(queue.status('a' * 32)['state'], 'failed')
                self.assertIn('ValueError', log.getvalue())
                self.assertNotIn('secret prompt text', log.getvalue())
            finally:
                queue.close()


@unittest.skipUnless(shutil.which('g++') and shutil.which('openssl') and (ROOT / 'grove.cpp').is_file()
                     and (ROOT / 'native.cpp').is_file() and (ROOT / 'models' / 'Grove-Nano-v0.4.grove').is_file(),
                     'needs g++, openssl, the decoder source and the bundled Nano model')
class EnrolledNativeWorkerOverTLS(unittest.TestCase):
    """Owner setup -> TLS worker serving a real decoder -> join -> coordinator answer."""

    def test_round_trip(self):
        import socket
        import ssl
        import threading
        from unittest.mock import patch
        from cluster_setup import import_worker
        from cluster_worker import WorkerServer, make_handler
        from cluster_client import Cluster
        with TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            binary = tmp / 'grove'
            subprocess.run(['g++', '-O2', '-std=c++17', str(ROOT / 'grove.cpp'), str(ROOT / 'native.cpp'),
                            '-o', str(binary)], check=True, timeout=600)
            with socket.socket() as probe:
                probe.bind(('127.0.0.1', 0))
                port = probe.getsockname()[1]
            home = tmp / 'pizero'
            join = setup_worker('pi-zero', '127.0.0.1', port, home, ['Grove-Nano-v0.4'], enable=False,
                                backend='native', models_dir=ROOT / 'models')
            base = home / '.config/grove/workers/pi-zero'
            token = json.loads(join.read_text())['token']
            cert, key = base / 'worker-cert.pem', base / 'worker-key.pem'
            found = resolve(['Grove-Nano-v0.4'], ROOT / 'models')
            worker = Worker(tmp / 'state', ['Grove-Nano-v0.4'],
                            inference=NativeInference(found, executable=binary, idle_seconds=60),
                            tests_enabled=False, backend='native')
            server = WorkerServer(('127.0.0.1', port), make_handler(worker, token))
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            context.load_cert_chain(cert, key)
            server.socket = context.wrap_socket(server.socket, server_side=True)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                coordinator = tmp / 'coordinator'
                import_worker(join, coordinator / 'cluster.json', coordinator)
                env = 'GROVE_WORKER_TOKEN_PI_ZERO'
                with patch.dict(os.environ, {env: token}), patch('cluster_client.Path.home', return_value=coordinator):
                    answer = Cluster(coordinator / 'cluster.json', tmp / 'c-state').complete(
                        'Grove-Nano-v0.4', 'hello there', 'You are Grove.', max_tokens=32)
                self.assertIsInstance(answer, str)
                self.assertTrue(answer)
                # The worker advertises inference only, and refuses tests even over TLS.
                self.assertEqual(worker.capabilities()['jobs'], ['inference'])
            finally:
                server.shutdown()
                server.server_close()
                worker.inference.close()


class ZeroWWizard(unittest.TestCase):
    def test_declining_the_final_prompt_changes_nothing_on_a_zero_w(self):
        from cluster_setup import wizard
        answers = ['worker', 'pi-zero', 'pi-zero.local', 'Grove-Micro-v0.4', 'no']
        with patch('cluster_setup.native_problem', return_value=''), \
             patch('pi_zero.is_zero_w', return_value=True), \
             patch('worker_native.self_test', return_value=0.5), \
             patch('worker_native.resolve', return_value={}), \
             patch('builtins.input', side_effect=answers), patch('builtins.print'), \
             patch('cluster_setup.setup_worker') as setup:
            wizard()
        setup.assert_not_called()

    def test_guided_setup_passes_native_backend_when_confirmed(self):
        from cluster_setup import wizard
        answers = ['worker', 'pi-zero', 'pi-zero.local', 'Grove-Micro-v0.4', 'yes']
        with patch('cluster_setup.native_problem', return_value=''), \
             patch('pi_zero.is_zero_w', return_value=True), \
             patch('worker_native.self_test', return_value=0.5), \
             patch('worker_native.resolve', return_value={}), \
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
