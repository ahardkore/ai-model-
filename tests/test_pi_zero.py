"""Raspberry Pi Zero W profile: detection, limits and the guards around them."""
import os
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

import assistant
import pi_zero
import worker


class Detection(unittest.TestCase):
    def test_board_strings_map_to_the_right_board(self):
        cases = {
            'Raspberry Pi Zero W Rev 1.1': 'zero-w',
            'raspberry pi zero w rev 1.1': 'zero-w',
            'Raspberry Pi Zero 2 W Rev 1.0': 'zero-2-w',
            'Raspberry Pi Zero Rev 1.3': 'pi',
            'Raspberry Pi 4 Model B Rev 1.4': 'pi',
            'Raspberry Pi 5 Model B Rev 1.0': 'pi',
            '': None,
            None: None,
            'Some Container Board': None,
        }
        for text, expected in cases.items():
            with self.subTest(board=text):
                self.assertEqual(pi_zero.parse_board(text), expected)

    def test_only_the_original_zero_w_with_a_32_bit_kernel_is_matched(self):
        board = 'Raspberry Pi Zero W Rev 1.1'
        self.assertTrue(pi_zero.is_zero_w(board, 'armv6l'))
        self.assertTrue(pi_zero.is_zero_w(board, 'armv7l'))
        # A 64-bit kernel cannot run on the Zero W; trust the kernel.
        self.assertFalse(pi_zero.is_zero_w(board, 'aarch64'))
        self.assertFalse(pi_zero.is_zero_w('Raspberry Pi Zero 2 W Rev 1.0', 'aarch64'))
        self.assertFalse(pi_zero.is_zero_w('Raspberry Pi 4 Model B Rev 1.4', 'aarch64'))

    def test_the_profile_is_off_unless_detected_or_asked_for(self):
        with patch.object(pi_zero, 'is_zero_w', return_value=False), \
             patch.dict(os.environ, {}, clear=False):
            os.environ.pop('GROVE_PROFILE', None)
            self.assertFalse(pi_zero.enabled())
            self.assertEqual(pi_zero.profile()['name'], 'default')
        with patch.object(pi_zero, 'is_zero_w', return_value=False), \
             patch.dict(os.environ, {'GROVE_PROFILE': 'zero'}, clear=False):
            self.assertTrue(pi_zero.enabled())


class OptOut(unittest.TestCase):
    def test_an_operator_can_turn_the_profile_off_on_matching_hardware(self):
        for value in ('default', 'off', '0', 'OFF'):
            with self.subTest(value=value), \
                 patch.object(pi_zero, 'is_zero_w', return_value=True), \
                 patch.dict(os.environ, {'GROVE_PROFILE': value}, clear=False):
                self.assertFalse(pi_zero.enabled(), 'an explicit opt-out must win')
                self.assertIsNone(pi_zero.blocked_action('train'))

    def test_aliases_and_mixed_case_enable_it(self):
        for value in ('zero', 'ZERO', 'zero-w', ' pi-zero-w '):
            with self.subTest(value=value), \
                 patch.object(pi_zero, 'is_zero_w', return_value=False), \
                 patch.dict(os.environ, {'GROVE_PROFILE': value}, clear=False):
                self.assertTrue(pi_zero.enabled())

    def test_the_board_string_is_read_once(self):
        pi_zero.board_name.cache_clear()
        self.addCleanup(pi_zero.board_name.cache_clear)
        with patch.object(Path, 'read_text', return_value='Raspberry Pi Zero W Rev 1.1\0') as read:
            first, second = pi_zero.board_name(), pi_zero.board_name()
        self.assertEqual(first, second)
        self.assertEqual(read.call_count, 1)


class Limits(unittest.TestCase):
    def setUp(self):
        # An explicit profile is how a non-Pi 512 MB board opts in, and it is
        # what lets these tests run anywhere.
        patcher = patch.dict(os.environ, {'GROVE_PROFILE': 'zero'}, clear=False)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_configure_sets_single_thread_defaults_and_keeps_operator_values(self):
        for key in pi_zero.ENV_DEFAULTS:
            if key != 'GROVE_PROFILE':
                os.environ.pop(key, None)
        os.environ['GROVE_INFERENCE_THREADS'] = '2'
        pi_zero.configure()
        self.assertEqual(os.environ['GROVE_INFERENCE_THREADS'], '2')
        self.assertEqual(os.environ['OMP_NUM_THREADS'], '1')
        self.assertEqual(os.environ['GROVE_MODEL_IDLE_SECONDS'], '60')
        self.assertEqual(pi_zero.profile()['inference_threads'], 1)
        # Repeating it must not overwrite what an operator chose.
        os.environ['GROVE_INFERENCE_THREADS'] = '3'
        pi_zero.configure()
        self.assertEqual(os.environ['GROVE_INFERENCE_THREADS'], '3')

    def test_only_small_native_models_are_allowed(self):
        self.assertTrue(pi_zero.model_allowed('models/Grove-Nano-v0.4.grove', 67 * 1024))
        self.assertTrue(pi_zero.model_allowed('models/Grove-Lite-Q4-v0.4.grove', 508 * 1024))
        self.assertFalse(pi_zero.model_allowed('models/Grove-Standard-v0.4.grove', 3 * 1024 * 1024))
        self.assertFalse(pi_zero.model_allowed('models/Grove-Potion-v0.9.npz', 60 * 1024))
        self.assertFalse(pi_zero.model_allowed('models/chat.gguf', 60 * 1024))

    def test_check_model_explains_each_unsupported_backend(self):
        for path, words in [
            ('models/chat.gguf', 'GGUF models are disabled'),
            ('ollama:llama3', 'Ollama models are disabled'),
            ('models/Grove-Word-v0.9.npz', r'NumPy \(\.npz\) models are disabled'),
            ('models/Grove-Standard-v0.4.grove', 'over the Pi Zero W limit'),
        ]:
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, words):
                pi_zero.check_model(path)

    def test_a_malformed_model_path_is_rejected_cleanly(self):
        with self.assertRaisesRegex(ValueError, 'not a usable file path'):
            pi_zero.check_model('models/bad\x00name.grove')

    def test_a_model_that_fits_passes_and_missing_files_still_raise_oserror(self):
        nano = Path('models/Grove-Nano-v0.4.grove')
        self.assertEqual(pi_zero.check_model(nano), nano.stat().st_size)
        with self.assertRaises(OSError):
            pi_zero.check_model('models/does-not-exist.grove')

    def test_load_engine_refuses_a_heavy_model_before_launching_anything(self):
        bot = assistant.Assistant.__new__(assistant.Assistant)
        bot.cfg = {'models': {'Big': 'models/Grove-Standard-v0.4.grove',
                              'Chat': 'models/chat.gguf'}}
        for name in ('Big', 'Chat'):
            with self.subTest(model=name), self.assertRaises(ValueError):
                bot.load_engine(name)
        self.assertFalse(hasattr(bot, 'engine'), 'no engine was created')

    def test_discover_skips_models_that_do_not_fit(self):
        with tempfile.TemporaryDirectory() as folder:
            small = Path(folder) / 'Grove-Nano-v0.4.grove'
            small.write_bytes(b'x' * (67 * 1024))
            large = Path(folder) / 'Grove-Plus-v0.4.grove'
            large.write_bytes(b'x' * (1024 * 1024 + 1))
            config = {'models': {}}
            worker.discover(config, Path(folder))
        self.assertEqual(config['models'], {'Native · Grove-Nano-v0.4': str(small)})

    def test_a_broken_model_symlink_does_not_break_discovery(self):
        with tempfile.TemporaryDirectory() as folder:
            good = Path(folder) / 'Grove-Nano-v0.4.grove'
            good.write_bytes(b'x' * 1024)
            (Path(folder) / 'Grove-Broken-v0.4.grove').symlink_to(Path(folder) / 'missing')
            config = {'models': {}}
            worker.discover(config, Path(folder))
        self.assertEqual(list(config['models']), ['Native · Grove-Nano-v0.4'])

    def test_heavy_actions_answer_with_a_reason(self):
        for action in ('train', 'codeDraft', 'researchBrowser', 'pauseAutonomy'):
            with self.subTest(action=action):
                message = pi_zero.blocked_action(action)
                self.assertIn(action, message)
                self.assertIn('Pi Zero W', message)
        for action in ('ask', 'listen', 'due', 'history', 'historyPage', 'releaseModel'):
            with self.subTest(action=action):
                self.assertIsNone(pi_zero.blocked_action(action))

    def test_a_missing_native_decoder_says_what_to_do(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(FileNotFoundError, 'install-zero-w.sh'):
                worker.Worker('models/Grove-Nano-v0.4.grove', executable=Path(folder) / 'grove')

    def test_worker_deadline_is_longer_here_but_always_bounded(self):
        os.environ.pop('GROVE_WORKER_TIMEOUT', None)
        self.assertEqual(pi_zero.worker_timeout(), 300)
        for value, expected in (('900', 900), ('1', 120), ('99999', 120), ('soon', 120)):
            with self.subTest(value=value), patch.dict(os.environ, {'GROVE_WORKER_TIMEOUT': value}, clear=False):
                self.assertEqual(pi_zero.worker_timeout(), expected)
        os.environ.pop('GROVE_PROFILE', None)
        with patch.object(pi_zero, 'is_zero_w', return_value=False):
            self.assertEqual(pi_zero.worker_timeout(), 120)

    def test_nothing_is_blocked_when_the_profile_is_off(self):
        os.environ.pop('GROVE_PROFILE', None)
        with patch.object(pi_zero, 'is_zero_w', return_value=False):
            self.assertIsNone(pi_zero.blocked_action('train'))
            self.assertTrue(pi_zero.model_allowed('models/chat.gguf', 10 ** 9))
            self.assertIsNone(pi_zero.check_model('models/Grove-Plus-v0.4.grove'))


class DashboardLimits(unittest.TestCase):
    def test_host_allowlist_stays_loopback_only_by_default(self):
        import dashboard
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop('GROVE_ALLOWED_HOSTS', None)
            hosts = dashboard.allowed_hosts()
        self.assertEqual(hosts, {'localhost:8080', '127.0.0.1:8080', '[::1]:8080'})

    def test_lan_hosts_are_an_explicit_opt_in_and_never_a_wildcard(self):
        import dashboard
        with patch.dict(os.environ, {'GROVE_ALLOWED_HOSTS': ' Grove.Local , 192.168.1.7,*, ,bad host '},
                        clear=False):
            hosts = dashboard.allowed_hosts()
        self.assertIn('grove.local:8080', hosts)
        self.assertIn('192.168.1.7:8080', hosts)
        self.assertNotIn('*', hosts)
        self.assertNotIn('bad host:8080', hosts)
        self.assertEqual(len(hosts), 5)

    def test_request_slots_stay_browser_safe_and_overridable(self):
        import dashboard
        with patch.dict(os.environ, {'GROVE_PROFILE': 'zero'}, clear=False):
            os.environ.pop('GROVE_HTTP_SLOTS', None)
            # A browser opens ~6 parallel connections for the dashboard assets;
            # a lower ceiling makes the server drop them and the page half-load.
            self.assertGreaterEqual(dashboard.http_slots(), 6)
            self.assertEqual(dashboard.http_slots(), pi_zero.profile()['http_slots'])
            os.environ['GROVE_HTTP_SLOTS'] = '4'
            self.assertEqual(dashboard.http_slots(), 4)
            os.environ['GROVE_HTTP_SLOTS'] = 'nonsense'
            self.assertEqual(dashboard.http_slots(), pi_zero.profile()['http_slots'])


@unittest.skipUnless(shutil.which('g++'), 'requires g++')
class NativeWithoutMultilib(unittest.TestCase):
    """The decoder must not refuse a 32-bit size_t runtime.

    A 32-bit build is the real target (ARMv6), so build one when the host has
    gcc-multilib and decode a real model with it; otherwise at least prove the
    normal 64-bit build still accepts every model in models/.
    """

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def build(self, flags):
        exe = self.folder / ('grove' + ''.join(flags).replace('-', ''))
        probe = subprocess.run(['g++', *flags, '-x', 'c++', '-', '-o', str(exe) + '.probe'],
                               input='int main(){return 0;}', text=True, capture_output=True)
        if probe.returncode:
            return None  # Toolchain cannot target that width here.
        built = subprocess.run(['g++', *flags, '-O2', '-std=c++17', 'grove.cpp', 'native.cpp', '-o', str(exe)],
                               capture_output=True)
        return exe if built.returncode == 0 else None

    def test_models_decode_identically(self):
        models = sorted(Path('models').glob('*.grove'))
        if not models:
            self.skipTest('no .grove models in models/')
        sample = [path for path in models if path.stat().st_size <= pi_zero.MAX_MODEL_BYTES][:3]
        outputs = {}
        for label, flags in (('64-bit', []), ('32-bit', ['-m32'])):
            exe = self.build(flags)
            if exe is None:
                continue
            outputs[label] = [subprocess.run([str(exe), str(path), 'hello', '8', '0'],
                                             capture_output=True, text=True, check=True).stdout
                              for path in sample]
        self.assertIn('64-bit', outputs)
        if '32-bit' in outputs:
            self.assertEqual(outputs['64-bit'], outputs['32-bit'])


class RollingCacheDefault(unittest.TestCase):
    """Rotary models default to the circular cache; the strict rebuild is opt-out.

    Both schemes agree byte for byte inside the window and can pick a different
    continuation once the window has wrapped, so the default is pinned by
    comparing it against each mode explicitly instead of against a fixture.
    """

    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        exe = Path(folder.name) / 'grove'
        built = subprocess.run(['g++', '-O2', '-std=c++17', 'grove.cpp', 'native.cpp',
                                '-o', str(exe)], capture_output=True)
        if built.returncode:
            raise unittest.SkipTest('g++ cannot build the decoder here')
        cls.exe = exe
        cls.models = [path for path in sorted(Path('models').glob('*.grove'))
                      if path.stat().st_size <= pi_zero.MAX_MODEL_BYTES
                      and grove_window(path) <= 128]
        if not cls.models:
            raise unittest.SkipTest('no small model in models/')

    def decode(self, path, prompt, count, rolling):
        env = dict(os.environ)
        env.pop('GROVE_ROLLING', None)
        if rolling is not None:
            env['GROVE_ROLLING'] = rolling
        return subprocess.run([str(self.exe), str(path), prompt, str(count)],
                              capture_output=True, text=True, check=True, env=env).stdout

    def test_default_is_the_cache_past_the_window(self):
        for path in self.models:
            with self.subTest(model=path.name):
                prompt, count = 'a' * (grove_window(path) + 32), 8
                default = self.decode(path, prompt, count, None)
                self.assertEqual(default, self.decode(path, prompt, count, '1'))
                self.assertEqual(default, self.decode(path, prompt, count, None))

    def test_both_schemes_agree_inside_the_window(self):
        for path in self.models:
            with self.subTest(model=path.name):
                default = self.decode(path, 'hello there', 16, None)
                self.assertEqual(default, self.decode(path, 'hello there', 16, '0'))
                self.assertEqual(default, self.decode(path, 'hello there', 16, '1'))

    def test_the_two_schemes_do_differ_somewhere(self):
        """Guards the test above from passing without exercising anything."""
        differing = [path.name for path in self.models
                     if self.decode(path, 'a' * (grove_window(path) + 32), 8, '0')
                     != self.decode(path, 'a' * (grove_window(path) + 32), 8, '1')]
        if not differing:
            self.fail('window schemes agree on every bundled model now; re-check '
                      'the rolling default by hand before trusting this test')


def grove_window(path):
    """Context window from the fixed little-endian header of a .grove file."""
    return struct.unpack_from('<9I', Path(path).read_bytes(), 8)[5]


class InstallerBuildLine(unittest.TestCase):
    """The board's own compiler line, checked without a board."""

    def installer(self):
        return (Path(__file__).resolve().parents[1] / 'install-zero-w.sh').read_text(encoding='utf8')

    def test_arm_targets_force_arm_state(self):
        text = self.installer()
        for machine, arch in (('armv6l', '-march=armv6'), ('armv7l', '-march=armv7-a')):
            with self.subTest(machine=machine):
                line = next(line for line in text.splitlines() if line.strip().startswith(machine + ')'))
                self.assertIn(arch, line)
                self.assertIn('-mfloat-abi=hard', line)
                # Debian/Ubuntu armhf g++ defaults to -mthumb, and Thumb-1 cannot
                # carry the hard-float VFP ABI: without -marm the Zero W build
                # dies with "sorry, unimplemented: Thumb-1 'hard-float' VFP ABI".
                self.assertIn('-marm', line)

    def test_armv6_build_omits_openmp(self):
        text = self.installer()
        build = next(line for line in text.splitlines() if 'grove.cpp native.cpp' in line and 'g++' in line)
        self.assertNotIn('-fopenmp', build)   # one core: the parallel loop is overhead
        self.assertIn('-std=c++17', build)


if __name__ == '__main__':
    unittest.main()
