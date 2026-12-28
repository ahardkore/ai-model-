"""Native (.grove) cluster worker for a Pi Zero W: resolution, inference, setup."""
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch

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


class ReplyWithinCap(unittest.TestCase):
    def test_a_reply_that_ends_on_its_own_marker_is_returned_as_is(self):
        from worker_native import finish_reply
        self.assertEqual(finish_reply('Hello there.', 256), 'Hello there.')
        self.assertEqual(finish_reply('Line one\nLine two', 256), 'Line one')
        self.assertEqual(finish_reply('', 256), '')

    def test_a_reply_cut_by_the_budget_ends_at_its_last_sentence(self):
        from worker_native import finish_reply
        raw = ('Grove keeps notes. ' * 20)[:256]
        reply = finish_reply(raw, 256)
        self.assertTrue(reply.endswith('.'))
        self.assertLessEqual(len(reply), 256)
        self.assertIn('Grove keeps notes.', reply)

    def test_a_budget_cut_with_no_sentence_end_is_kept_rather_than_emptied(self):
        from worker_native import finish_reply
        raw = 'a' * 256
        self.assertEqual(finish_reply(raw, 256), raw)

    def test_the_worker_advertises_its_cap_and_the_coordinator_clamps_to_it(self):
        from cluster_client import clamp_budget
        from worker_native import NativeInference, MAX_OUTPUT
        self.assertEqual(NativeInference.max_output, MAX_OUTPUT)
        self.assertEqual(clamp_budget({'kind': 'inference'}, MAX_OUTPUT)['max_tokens'], MAX_OUTPUT)
        self.assertEqual(clamp_budget({'kind': 'inference', 'max_tokens': 32}, MAX_OUTPUT)['max_tokens'], 32)
        self.assertNotIn('max_tokens', clamp_budget({'kind': 'inference'}, None))
        self.assertNotIn('max_tokens', clamp_budget({'kind': 'inference'}, 'many'))

    def test_a_native_worker_reports_its_cap_in_capabilities(self):
        with TemporaryDirectory() as root:
            from worker_native import MAX_OUTPUT
            native = NativeInference({}, factory=Factory())
            worker = Worker(root, [], inference=native, tests_enabled=False, backend='native')
            self.assertEqual(worker.max_output, MAX_OUTPUT)
            worker.queue.close()
        with TemporaryDirectory() as other:
            ollama = Worker(other, [], inference=None, backend='ollama')
            self.assertIsNone(ollama.max_output)
            ollama.queue.close()


class SpeedGate(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        models = Path(self.tmp.name) / 'models'
        models.mkdir()
        (models / 'Grove-Micro-v0.4.grove').write_bytes(b'x' * 16)
        self.dir = Path(self.tmp.name)

    def test_a_fast_board_passes_and_a_too_slow_board_is_refused_unless_accepted(self):
        from cluster_setup import check_native_speed
        with patch('builtins.print'):
            self.assertEqual(check_native_speed('Grove-Micro-v0.4', self.dir, measure=lambda p: 0.2), 'fast')
            with self.assertRaisesRegex(ValueError, 'time out'):
                check_native_speed('Grove-Micro-v0.4', self.dir, measure=lambda p: 10_000.0)
            self.assertEqual(check_native_speed('Grove-Micro-v0.4', self.dir, accept_slow=True,
                                                measure=lambda p: 10_000.0), 'too_slow')

    def test_a_decoder_that_cannot_run_is_reported_clearly(self):
        from cluster_setup import check_native_speed
        def broken(path):
            raise RuntimeError('boom')
        with self.assertRaisesRegex(ValueError, 'decoder check failed \\(RuntimeError\\)'):
            check_native_speed('Grove-Micro-v0.4', self.dir, measure=broken)

    def test_an_unknown_model_is_refused_before_the_decoder_runs(self):
        from cluster_setup import check_native_speed
        calls = []
        with self.assertRaises(ValueError):
            check_native_speed('Nope', self.dir, measure=lambda p: calls.append(p) or 0.1)
        self.assertEqual(calls, [])


class InstallerWorkerRole(unittest.TestCase):
    def run_installer(self, *args):
        root = Path(__file__).resolve().parents[1]
        with TemporaryDirectory() as unit_dir:
            return subprocess.run(['sh', 'install-zero-w.sh', '--force', '--unit-dir', unit_dir, *args],
                                  cwd=root, capture_output=True, text=True, timeout=120)

    def test_worker_role_plans_a_valid_id_and_the_worker_then_mode_switch(self):
        import re
        result = self.run_installer('--dry-run', '--worker')
        self.assertEqual(result.returncode, 0, result.stderr)
        plan = next(line for line in result.stdout.splitlines() if 'cluster_setup.py worker' in line)
        worker_id = re.search(r'--id (\S+)', plan).group(1)
        self.assertRegex(worker_id, r'^[a-z][a-z0-9-]{0,31}$')
        self.assertIn('--backend native', plan)
        self.assertIn('plan: python3 cluster_setup.py mode worker', result.stdout)

    def test_worker_role_needs_the_service(self):
        result = self.run_installer('--dry-run', '--worker', '--no-service')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('--worker needs the service', result.stderr)

    def test_the_summary_offers_both_roles_and_the_optional_steps(self):
        result = self.run_installer('--dry-run')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('--zram', (Path(__file__).resolve().parents[1] / 'install-zero-w.sh').read_text(encoding='utf8'))
        text = (Path(__file__).resolve().parents[1] / 'install-zero-w.sh').read_text(encoding='utf8')
        self.assertIn('cluster_setup.py mode worker', text)
        self.assertIn('cluster_setup.py mode local', text)
        self.assertIn('raspi-config', text)


class ServiceActivation(unittest.TestCase):
    @unittest.skipUnless(shutil.which('openssl'), 'OpenSSL is needed for enrollment certificates')
    def test_a_missing_user_session_gets_a_specific_fix(self):
        with TemporaryDirectory() as tmp:
            models = Path(tmp) / 'models'
            models.mkdir()
            (models / 'Grove-Micro-v0.4.grove').write_bytes(b'x' * 16)
            real_run = subprocess.run
            def no_session(cmd, **options):
                if cmd and cmd[0] == 'systemctl':
                    raise subprocess.CalledProcessError(1, cmd)
                return real_run(cmd, **options)
            with patch('cluster_setup.subprocess.run', side_effect=no_session):
                with self.assertRaisesRegex(ValueError, 'systemd user session is not available'):
                    setup_worker('pi-zero', '127.0.0.1', 8091, Path(tmp) / 'home', ['Grove-Micro-v0.4'],
                                 enable=True, backend='native', models_dir=models)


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
        answers = ['worker', 'pi-zero', 'pi-zero.local', 'Grove-Micro-v0.4', 'yes', 'no']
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


class ModeSwitch(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.unit_dir = Path(self.tmp.name)
        (self.unit_dir / 'grove.service').write_text('[Service]\n')
        (self.unit_dir / 'grove-worker-pi-zero.service').write_text('[Service]\n')

    def run_switch(self, mode, **kwargs):
        from cluster_setup import switch_mode
        calls = []
        def fake(cmd, **options):
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, '', '')
        lines = []
        switch_mode(mode, self.unit_dir, run=fake, say=lines.append, **kwargs)
        return calls, lines

    def test_worker_mode_stops_the_dashboard_before_starting_the_worker(self):
        calls, _ = self.run_switch('worker')
        self.assertEqual(calls, [
            ['systemctl', '--user', 'stop', 'grove.service'],
            ['systemctl', '--user', 'disable', 'grove.service'],
            ['systemctl', '--user', 'enable', 'grove-worker-pi-zero.service'],
            ['systemctl', '--user', 'start', 'grove-worker-pi-zero.service'],
        ])

    def test_local_mode_stops_the_worker_and_starts_the_dashboard(self):
        calls, _ = self.run_switch('local')
        self.assertEqual(calls, [
            ['systemctl', '--user', 'stop', 'grove-worker-pi-zero.service'],
            ['systemctl', '--user', 'disable', 'grove-worker-pi-zero.service'],
            ['systemctl', '--user', 'enable', 'grove.service'],
            ['systemctl', '--user', 'start', 'grove.service'],
        ])

    def test_dry_run_prints_the_steps_and_changes_nothing(self):
        calls, lines = self.run_switch('worker', dry_run=True)
        self.assertEqual(calls, [])
        self.assertTrue(any('start grove-worker-pi-zero.service' in line for line in lines))

    def test_a_failed_step_stops_the_switch_with_the_unit_named(self):
        from cluster_setup import switch_mode
        def failing(cmd, **options):
            return subprocess.CompletedProcess(cmd, 1 if 'start' in cmd else 0, '', 'boom')
        with self.assertRaisesRegex(ValueError, 'start grove-worker-pi-zero.service failed'):
            switch_mode('worker', self.unit_dir, run=failing, say=lambda *a: None)

    def test_ambiguous_or_missing_units_are_explained(self):
        (self.unit_dir / 'grove-worker-pi-two.service').write_text('[Service]\n')
        with self.assertRaisesRegex(ValueError, 'Choose --id'):
            self.run_switch('worker')
        calls, _ = self.run_switch('worker', worker_id='pi-two')
        self.assertIn(['systemctl', '--user', 'start', 'grove-worker-pi-two.service'], calls)
        empty = Path(self.tmp.name) / 'empty'
        empty.mkdir()
        from cluster_setup import switch_mode
        with self.assertRaisesRegex(ValueError, 'run cluster_setup.py worker first'):
            switch_mode('worker', empty, run=lambda *a, **k: None, say=lambda *a: None)
        with self.assertRaisesRegex(ValueError, 'install-zero-w.sh'):
            switch_mode('local', empty, run=lambda *a, **k: None, say=lambda *a: None)

    def test_status_reads_active_and_enabled_without_changing_anything(self):
        from cluster_setup import unit_states
        answers = {'is-active': 'active', 'is-enabled': 'disabled'}
        calls = []
        def fake(cmd, **options):
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, answers[cmd[-2]] + '\n', '')
        states = unit_states(self.unit_dir, run=fake)
        self.assertEqual(states['grove-worker-pi-zero.service'], {'active': 'active', 'enabled': 'disabled'})
        self.assertTrue(all(cmd[2] in ('is-active', 'is-enabled') for cmd in calls))


class SpeedVerdict(unittest.TestCase):
    def test_bands_follow_the_full_reply_estimate(self):
        from worker_native import speed_verdict, MAX_OUTPUT, DECODER_TIMEOUT
        self.assertEqual(speed_verdict(0.1)[0], 'fast')
        slow_seconds = (DECODER_TIMEOUT * 0.75) / MAX_OUTPUT * 8
        self.assertEqual(speed_verdict(slow_seconds)[0], 'slow')
        self.assertEqual(speed_verdict(10_000)[0], 'too_slow')

    def test_wizard_warns_and_stops_when_a_full_reply_would_time_out(self):
        from cluster_setup import wizard
        answers = ['worker', 'pi-zero', 'pi-zero.local', 'Grove-Micro-v0.4', 'no']
        with patch('cluster_setup.native_problem', return_value=''), \
             patch('pi_zero.is_zero_w', return_value=True), \
             patch('worker_native.self_test', return_value=10_000.0), \
             patch('worker_native.resolve', return_value={}), \
             patch('builtins.input', side_effect=answers), patch('builtins.print'), \
             patch('cluster_setup.setup_worker') as setup:
            wizard()
        setup.assert_not_called()


class InstallerZram(unittest.TestCase):
    def test_zram_is_planned_only_when_asked_and_changes_nothing_on_dry_run(self):
        root = Path(__file__).resolve().parents[1]
        with TemporaryDirectory() as unit_dir:
            plain = subprocess.run(['sh', 'install-zero-w.sh', '--dry-run', '--force', '--unit-dir', unit_dir],
                                   cwd=root, capture_output=True, text=True, timeout=120)
            self.assertNotIn('zram', plain.stdout)
            zram = subprocess.run(['sh', 'install-zero-w.sh', '--dry-run', '--force', '--zram', '--unit-dir', unit_dir],
                                  cwd=root, capture_output=True, text=True, timeout=120)
            self.assertEqual(zram.returncode, 0, zram.stderr)
            self.assertIn('plan: sudo apt-get install -y zram-tools', zram.stdout)
            self.assertIn('ALGO=lz4', zram.stdout)
            self.assertIn('systemctl enable --now zramswap.service', zram.stdout)
            self.assertNotIn('building the native decoder', zram.stdout)

    def test_the_armv6_build_is_tuned_for_the_arm1176(self):
        text = (Path(__file__).resolve().parents[1] / 'install-zero-w.sh').read_text(encoding='utf8')
        line = next(line for line in text.splitlines() if line.strip().startswith('armv6l)'))
        self.assertIn('-mtune=arm1176jzf-s', line)
        self.assertIn('-march=armv6', line)


if __name__ == '__main__':
    unittest.main()


class ReceiptArchive(unittest.TestCase):
    """A long-running board must keep accepting jobs; finished receipts are pruned."""

    def test_full_archive_of_finished_jobs_prunes_and_keeps_accepting(self):
        import time
        from autonomy_store import Store
        from worker_queue import WorkerQueue
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = Store(root)
            for n in range(1000):
                identifier = '%032x' % (n + 1)
                store.put('job', identifier, dict(job_id=identifier, state='done', fingerprint='f%d' % n,
                                                  result={'n': n}, updated=time.time()))
            queue = WorkerQueue(root, lambda payload: {'ok': payload['n']})
            self.addCleanup(queue.close)
            new = '%032x' % 5000
            # The worker thread may finish the job before submit() returns.
            self.assertIn(queue.submit(new, {'n': 7})['state'], ('queued', 'done'))
            deadline = time.monotonic() + 5
            while queue.status(new)['state'] != 'done' and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertEqual(queue.status(new)['result'], {'ok': 7})
            with store.connect() as db:
                finished = db.execute("SELECT count(*) FROM worker_job_index WHERE state IN ('done','failed')").fetchone()[0]
            self.assertLessEqual(finished, 501)  # 500 kept, plus the job just accepted
            # The newest receipt is kept; the oldest finished one is gone.
            self.assertEqual(queue.status('%032x' % 1)['state'], 'not_found')
            self.assertEqual(queue.status(new)['state'], 'done')


class RestartPolicy(unittest.TestCase):
    """A configuration problem must stop the service, not restart it forever."""

    @unittest.skipIf((Path(__file__).resolve().parents[1] / 'grove').exists(),
                     'a built decoder is present; the missing-decoder path is not reachable')
    def test_missing_decoder_exits_with_the_configuration_code(self):
        import subprocess, sys
        root = Path(__file__).resolve().parents[1]
        with TemporaryDirectory() as tmp:
            models = Path(tmp) / 'models'
            models.mkdir()
            env = dict(os.environ, GROVE_WORKER_TOKEN='x' * 40)
            result = subprocess.run(
                [sys.executable, str(root / 'cluster_worker.py'), '--backend', 'native',
                 '--model', 'Grove-Micro-v0.4', '--models-dir', str(models),
                 '--state', str(Path(tmp) / 'state'), '--port', '0'],
                capture_output=True, text=True, timeout=60, env=env, cwd=str(root))
        self.assertEqual(result.returncode, 78, result.stderr)
        self.assertIn('native decoder', result.stderr)
        self.assertNotIn('Traceback', result.stderr)

    def test_generated_worker_unit_stops_on_configuration_error_and_rate_limits(self):
        import shutil
        with TemporaryDirectory() as tmp:
            home = Path(tmp) / 'home'
            models = Path(tmp) / 'models'
            models.mkdir()
            (models / 'Grove-Micro-v0.4.grove').write_bytes(b'x' * 16)
            if shutil.which('openssl') is None:
                self.skipTest('OpenSSL is needed for enrolment certificates')
            setup_worker('pi-zero', '127.0.0.1', 8091, home, ['Grove-Micro-v0.4'],
                         enable=False, backend='native', models_dir=models)
            unit = (home / '.config/systemd/user/grove-worker-pi-zero.service').read_text()
        self.assertIn('RestartPreventExitStatus=78', unit)
        self.assertIn('StartLimitBurst=', unit)
        self.assertIn('StartLimitIntervalSec=', unit)
        self.assertIn('Restart=on-failure', unit)


class GuidedSetupSteps(unittest.TestCase):
    """The Zero W wizard: a sensible address, no loopback, a mode switch, and the join step."""

    def _run(self, answers, lan='192.168.1.20', printed=None):
        from cluster_setup import wizard
        printed = [] if printed is None else printed
        with patch('cluster_setup.native_problem', return_value=''), \
             patch('cluster_setup.lan_address', return_value=lan), \
             patch('pi_zero.is_zero_w', return_value=True), \
             patch('worker_native.self_test', return_value=0.5), \
             patch('worker_native.resolve', return_value={}), \
             patch('builtins.input', side_effect=answers), \
             patch('builtins.print', side_effect=lambda *a, **k: printed.append(' '.join(map(str, a)))), \
             patch('cluster_setup.setup_worker', return_value=Path('/tmp/pi-zero.enrollment.json')) as setup, \
             patch('cluster_setup.switch_mode') as switch:
            wizard()
        return setup, switch, printed

    def test_host_defaults_to_the_lan_address_not_the_hostname(self):
        setup, _, _ = self._run(['worker', 'pi-zero', '', 'Grove-Micro-v0.4', 'yes', 'no'])
        self.assertEqual(setup.call_args.args[1], '192.168.1.20')

    def test_loopback_host_is_refused_before_anything_is_written(self):
        setup, switch, printed = self._run(['worker', 'pi-zero', '127.0.0.1'])
        setup.assert_not_called()
        switch.assert_not_called()
        self.assertTrue(any('only works on this board' in line for line in printed))

    def test_lan_address_helper_sends_nothing_and_reads_the_route(self):
        from cluster_setup import lan_address
        fake = MagicMock()
        fake.__enter__.return_value = fake
        fake.getsockname.return_value = ('192.168.1.20', 54321)
        with patch('cluster_setup.socket.socket', return_value=fake):
            self.assertEqual(lan_address(), '192.168.1.20')
        fake.connect.assert_called_once()
        fake.sendto.assert_not_called()
        fake.send.assert_not_called()

    def test_mode_switch_is_offered_and_runs_only_on_yes(self):
        setup, switch, _ = self._run(['worker', 'pi-zero', 'pi-zero.local', 'Grove-Micro-v0.4', 'yes', 'yes'])
        switch.assert_called_once()
        self.assertEqual(switch.call_args.args[0], 'worker')
        self.assertEqual(switch.call_args.kwargs.get('worker_id'), 'pi-zero')

    def test_mode_switch_is_skipped_on_no(self):
        setup, switch, _ = self._run(['worker', 'pi-zero', 'pi-zero.local', 'Grove-Micro-v0.4', 'yes', 'no'])
        setup.assert_called_once()
        switch.assert_not_called()

    def test_closing_message_names_the_join_command(self):
        _, _, printed = self._run(['worker', 'pi-zero', 'pi-zero.local', 'Grove-Micro-v0.4', 'yes', 'no'])
        self.assertTrue(any('cluster_setup.py join /tmp/pi-zero.enrollment.json' in line for line in printed))



class BoardHealth(unittest.TestCase):
    """What the coordinator shows about a board: temperature and recent replies."""

    def test_board_temperature_reads_millidegrees_and_rejects_bad_values(self):
        from pi_zero import board_temperature
        with TemporaryDirectory() as tmp:
            good = Path(tmp) / 'temp'
            good.write_text('52300\n')
            self.assertEqual(board_temperature(good), 52.3)
            good.write_text('abc')
            self.assertIsNone(board_temperature(good))
            good.write_text('999000')
            self.assertIsNone(board_temperature(good))
            self.assertIsNone(board_temperature(Path(tmp) / 'missing'))

    def test_worker_counts_replies_and_timing_but_not_busy_rejections(self):
        import cluster_worker
        with TemporaryDirectory() as tmp:
            outcomes = iter(['answer', RuntimeError('decoder stopped')])
            def inference(*args, **kwargs):
                value = next(outcomes)
                if isinstance(value, Exception):
                    raise value
                return value
            worker = cluster_worker.Worker(Path(tmp) / 'state', ['Grove-Micro-v0.4'],
                                           inference=inference, tests_enabled=False, backend='native')
            job = dict(kind='inference', model='Grove-Micro-v0.4', question='hi', policy='')
            self.assertEqual(worker.execute(job), {'content': 'answer'})
            with self.assertRaises(RuntimeError):
                worker.execute(job)
            self.assertTrue(worker.slot.acquire(blocking=False))
            try:
                with self.assertRaisesRegex(ValueError, 'busy'):
                    worker.execute(job)
            finally:
                worker.slot.release()
            stats = worker.replies.snapshot()
            self.assertEqual((stats['replies_ok'], stats['replies_failed']), (1, 1))
            self.assertIs(stats['last_reply_ok'], False)
            self.assertGreaterEqual(stats['last_reply_seconds'], 0)
            self.assertIn('last_reply_at', stats)

    def test_coordinator_keeps_only_well_formed_health_fields(self):
        from network_workers import public_health
        caps = dict(host=dict(temperature_c=55.5),
                    recent_replies=dict(replies_ok=3, replies_failed=1, last_reply_ok=True,
                                        last_reply_seconds=4.2, last_reply_at=1.0, junk='<script>'))
        clean = public_health(caps)
        self.assertEqual(clean['temperature_c'], 55.5)
        self.assertEqual(clean['recent_replies'],
                         dict(replies_ok=3, replies_failed=1, last_reply_ok=True,
                              last_reply_seconds=4.2, last_reply_at=1.0))
        hostile = public_health(dict(host=dict(temperature_c=True),
                                     recent_replies=dict(replies_ok='3', last_reply_seconds=-5)))
        self.assertIsNone(hostile['temperature_c'])
        self.assertEqual(hostile['recent_replies'], {})
        self.assertIsNone(public_health({})['temperature_c'])


class ModelChoice(unittest.TestCase):
    """The wizard's default model is the best one this board can answer in time, not a fixed name."""

    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for tag in ('Grove-Lite-Q4-v0.4', 'Grove-Micro-v0.4', 'Grove-Nano-v0.4'):
            (self.root / (tag + '.grove')).write_bytes(b'x' * 16)

    GOOD = 'A grove is a small group of trees.'

    def measure(self, seconds_by_tag, replies=None):
        replies = replies or {}
        def measure(path):
            value = seconds_by_tag[path.stem]
            if isinstance(value, Exception):
                raise value
            return value, replies.get(path.stem, self.GOOD)
        return measure

    def test_a_fast_model_that_gives_noise_is_skipped(self):
        from worker_native import choose_model
        # Nano is the fastest, but its reply is noise; Micro answers in time and is chosen.
        choice = choose_model(['Grove-Micro-v0.4', 'Grove-Nano-v0.4'], self.root,
                              self.measure({'Grove-Micro-v0.4': 40, 'Grove-Nano-v0.4': 8},
                                           {'Grove-Nano-v0.4': 'niry'}))
        self.assertEqual(choice['tag'], 'Grove-Micro-v0.4')

    def test_no_model_with_a_real_answer_returns_none(self):
        from worker_native import choose_model
        self.assertIsNone(choose_model(['Grove-Micro-v0.4'], self.root,
                                       self.measure({'Grove-Micro-v0.4': 1}, {'Grove-Micro-v0.4': 'A ue.'})))

    def test_answers_well_needs_real_words(self):
        from worker_native import answers_well
        self.assertTrue(answers_well('A sequence of characters.'))
        self.assertTrue(answers_well('A unit of potential difference.'))
        self.assertFalse(answers_well('A ue.'))
        self.assertFalse(answers_well('niry'))
        self.assertFalse(answers_well('An'))
        self.assertFalse(answers_well('1234 5678 9012'))
        self.assertFalse(answers_well(''))
        self.assertFalse(answers_well(None))

    def test_prefers_the_best_model_that_answers_in_time(self):
        from worker_native import choose_model
        # 64 characters in 80 s is about 320 s per full reply: too slow, so Micro is chosen.
        choice = choose_model(['Grove-Lite-Q4-v0.4', 'Grove-Micro-v0.4', 'Grove-Nano-v0.4'], self.root,
                              self.measure({'Grove-Lite-Q4-v0.4': 80, 'Grove-Micro-v0.4': 40, 'Grove-Nano-v0.4': 8}))
        self.assertEqual(choice['tag'], 'Grove-Micro-v0.4')
        self.assertEqual(choice['band'], 'slow')

    def test_a_model_that_fails_its_check_is_skipped(self):
        from worker_native import choose_model
        choice = choose_model(['Grove-Lite-Q4-v0.4', 'Grove-Nano-v0.4'], self.root,
                              self.measure({'Grove-Lite-Q4-v0.4': RuntimeError('broken'), 'Grove-Nano-v0.4': 8}))
        self.assertEqual(choice['tag'], 'Grove-Nano-v0.4')

    def test_when_nothing_fits_the_fastest_is_reported_as_too_slow(self):
        from worker_native import choose_model
        choice = choose_model(['Grove-Lite-Q4-v0.4', 'Grove-Micro-v0.4'], self.root,
                              self.measure({'Grove-Lite-Q4-v0.4': 320, 'Grove-Micro-v0.4': 160}))
        self.assertEqual(choice['tag'], 'Grove-Micro-v0.4')
        self.assertEqual(choice['band'], 'too_slow')

    def test_no_usable_candidates_returns_none(self):
        from worker_native import choose_model
        self.assertIsNone(choose_model([], self.root, self.measure({})))
        self.assertIsNone(choose_model(['Grove-Nano-v0.4'], self.root,
                                       self.measure({'Grove-Nano-v0.4': RuntimeError('broken')})))


class ModelDefaultInWizard(unittest.TestCase):
    def test_the_wizard_defaults_to_the_measured_best_model(self):
        from cluster_setup import wizard
        def timed(path):
            # Lite-Q4 is too slow on this board; Micro answers within the limit.
            seconds = {'Grove-Lite-Q4-v0.4': 80.0, 'Grove-Micro-v0.4': 40.0}.get(path.stem, 8.0)
            return seconds, 'A grove is a small group of trees.'

        answers = ['worker', 'pi-zero', 'pi-zero.local', '', 'yes', 'no']
        printed = []
        with patch('cluster_setup.native_problem', return_value=''), \
             patch('pi_zero.is_zero_w', return_value=True), \
             patch('worker_native.probe', side_effect=timed), \
             patch('worker_native.self_test', return_value=0.5), \
             patch('worker_native.resolve', return_value={}), \
             patch('builtins.input', side_effect=answers), \
             patch('builtins.print', side_effect=lambda *a, **k: printed.append(' '.join(map(str, a)))), \
             patch('cluster_setup.setup_worker', return_value=Path('/tmp/pi-zero.enrollment.json')) as setup:
            wizard()
        self.assertEqual(setup.call_args.args[4], ['Grove-Micro-v0.4'])
        self.assertTrue(any('Best model for this board: Grove-Micro-v0.4' in line for line in printed))
