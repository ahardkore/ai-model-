"""Low-power profile, Windows priority mapping, busy-server replies, doctor.

The profile is deliberately narrow: it changes resource defaults and nothing
else, so these tests also pin down that it never blocks a feature, never
overrides an operator value and never touches a model or a setting.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import cpu_policy
import dashboard
import grove_doctor
import hardware
import low_power
import memory_policy

ROOT = Path(__file__).resolve().parents[1]
MIB = 1024 * 1024


class ProfileDefaults(unittest.TestCase):
    def setUp(self):
        self.environment = patch.dict(os.environ, {}, clear=False)
        self.environment.start()
        self.addCleanup(self.environment.stop)
        os.environ.pop('GROVE_PROFILE', None)

    def test_the_profile_is_off_unless_asked_for(self):
        self.assertFalse(low_power.enabled())
        self.assertEqual(low_power.profile()['name'], 'default')
        for value in ('', 'default', 'zero', 'off', 'desktop', 'LAPTOPPC'):
            with self.subTest(value=value), patch.dict(os.environ, {'GROVE_PROFILE': value}):
                self.assertFalse(low_power.enabled())

    def test_aliases_are_case_insensitive_and_enable_it(self):
        for value in ('laptop', 'LAPTOP', ' low-power ', 'low_power', 'eco', 'power-saver'):
            with self.subTest(value=value), patch.dict(os.environ, {'GROVE_PROFILE': value}):
                self.assertTrue(low_power.enabled())
                self.assertEqual(low_power.profile()['name'], 'laptop')

    def test_configure_sets_resource_defaults_and_keeps_operator_values(self):
        for key in low_power.ENV_DEFAULTS:
            os.environ.pop(key, None)
        os.environ['GROVE_PROFILE'] = 'laptop'
        os.environ['GROVE_INFERENCE_THREADS'] = '3'
        low_power.configure()
        self.assertEqual(os.environ['GROVE_INFERENCE_THREADS'], '3', 'operator choice wins')
        for key, value in low_power.ENV_DEFAULTS.items():
            if key == 'GROVE_INFERENCE_THREADS':
                continue
            self.assertEqual(os.environ[key], value, key)
        self.assertEqual(os.environ['GROVE_MODEL_IDLE_SECONDS'], '300')
        # Autonomy is on by default even under the profile: configure()
        # must not switch it off behind the operator's back.
        self.assertNotIn('GROVE_IDLE_AUTONOMY', os.environ)
        self.assertTrue(low_power.autonomy_allowed())
        # Repeating it must not overwrite a later operator decision.
        os.environ['OMP_NUM_THREADS'] = '2'
        low_power.configure()
        self.assertEqual(os.environ['OMP_NUM_THREADS'], '2')

    def test_configure_does_nothing_when_the_profile_is_off(self):
        for key in low_power.ENV_DEFAULTS:
            os.environ.pop(key, None)
        low_power.configure()
        for key in low_power.ENV_DEFAULTS:
            self.assertNotIn(key, os.environ, key)

    def test_the_profile_never_blocks_a_feature_or_a_model(self):
        # It is the *other* profile (pi_zero) that refuses work. Turning this
        # one on must not change what Grove is willing to do.
        import pi_zero
        with patch.dict(os.environ, {'GROVE_PROFILE': 'laptop'}):
            self.assertIsNone(pi_zero.blocked_action('train'))
            self.assertIsNone(pi_zero.blocked_action('researchBrowser'))
            self.assertIsNone(pi_zero.check_model('models/Grove-Standard-v0.4.grove'))
            self.assertTrue(pi_zero.model_allowed('models/chat.gguf', 10 ** 9))

    def test_autonomy_defaults_to_allowed_and_can_be_switched_off(self):
        os.environ.pop('GROVE_IDLE_AUTONOMY', None)
        self.assertTrue(low_power.autonomy_allowed(), 'a fresh install keeps its behaviour')
        for value in ('0', 'off', 'FALSE', 'no', 'disabled'):
            with self.subTest(value=value), patch.dict(os.environ, {'GROVE_IDLE_AUTONOMY': value}):
                self.assertFalse(low_power.autonomy_allowed())
        for value in ('1', 'on', 'yes', ''):
            with self.subTest(value=value), patch.dict(os.environ, {'GROVE_IDLE_AUTONOMY': value}):
                self.assertTrue(low_power.autonomy_allowed())

    def test_an_unset_autonomy_variable_is_on_by_default(self):
        # Autonomy is on by default under every profile, including the
        # low-power one; only an explicit GROVE_IDLE_AUTONOMY=0 stops it.
        # A reader that never called configure() must still see the same
        # policy the dashboard would apply.
        os.environ.pop('GROVE_IDLE_AUTONOMY', None)
        with patch.dict(os.environ, {'GROVE_PROFILE': 'laptop'}):
            self.assertTrue(low_power.autonomy_allowed(),
                            'the low-power profile no longer disables autonomy')
        os.environ.pop('GROVE_PROFILE', None)
        self.assertTrue(low_power.autonomy_allowed())

    def test_resolved_reports_effective_values_without_mutating_the_environment(self):
        for key in low_power.ENV_DEFAULTS:
            os.environ.pop(key, None)
        os.environ['GROVE_PROFILE'] = 'laptop'
        effective = low_power.resolved()
        self.assertEqual(effective['GROVE_MODEL_IDLE_SECONDS'], '300')
        self.assertEqual(effective['GROVE_INFERENCE_THREADS'], '1')
        self.assertNotIn('GROVE_MODEL_IDLE_SECONDS', os.environ, 'reporting must not apply it')
        os.environ['GROVE_INFERENCE_THREADS'] = '4'
        self.assertEqual(low_power.resolved()['GROVE_INFERENCE_THREADS'], '4')

    def test_modest_host_detection_uses_cpus_then_memory(self):
        with patch('low_power.host_memory_mib', return_value={'MemTotal': 16384, 'MemAvailable': 12000}):
            self.assertTrue(low_power.modest(cpus=4))
            self.assertFalse(low_power.modest(cpus=8))
        with patch('low_power.host_memory_mib', return_value={'MemTotal': 16384, 'MemAvailable': 2048}):
            self.assertTrue(low_power.modest(cpus=8), 'little headroom is also modest')
        with patch('low_power.host_memory_mib', return_value={'MemTotal': 4096, 'MemAvailable': 3900}):
            self.assertTrue(low_power.modest(cpus=8))
        with patch('low_power.host_memory_mib', return_value={}):
            self.assertFalse(low_power.modest(cpus=16), 'unknown memory is not a small host')

    def test_suggestion_only_when_it_would_help(self):
        with patch.object(low_power, 'enabled', return_value=True), \
             patch.object(low_power, 'modest', return_value=True):
            self.assertIsNone(low_power.suggestion(), 'never nag while it is on')
        with patch.object(low_power, 'enabled', return_value=False), \
             patch.object(low_power, 'modest', return_value=False):
            self.assertIsNone(low_power.suggestion())
        with patch.object(low_power, 'enabled', return_value=False), \
             patch.object(low_power, 'modest', return_value=True), \
             patch.object(low_power, 'host_memory_mib', return_value={'MemTotal': 16384}):
            self.assertIn('GROVE_PROFILE=laptop', low_power.suggestion())


class CpuPolicyIntegration(unittest.TestCase):
    def test_configure_cpu_threads_applies_the_profile_before_numpy_imports(self):
        keys = tuple(low_power.ENV_DEFAULTS)
        with patch.dict(os.environ, {'GROVE_PROFILE': 'laptop', 'GROVE_INFERENCE_THREADS': '1'},
                        clear=False):
            for key in keys:
                if key not in ('GROVE_PROFILE', 'GROVE_INFERENCE_THREADS'):
                    os.environ.pop(key, None)
            cpu_policy.configure_cpu_threads()
            for key, value in low_power.ENV_DEFAULTS.items():
                self.assertEqual(os.environ[key], value, key)

    def test_the_profile_defaults_to_one_decoding_thread(self):
        with patch.object(cpu_policy, 'available_cpus', return_value=8):
            with patch.dict(os.environ, {'GROVE_PROFILE': 'laptop'}, clear=False):
                os.environ.pop('GROVE_INFERENCE_THREADS', None)
                self.assertEqual(cpu_policy.inference_threads(), 1)
                os.environ['GROVE_INFERENCE_THREADS'] = '4'
                self.assertEqual(cpu_policy.inference_threads(), 4, 'an explicit choice wins')
                del os.environ['GROVE_INFERENCE_THREADS']
            os.environ.pop('GROVE_PROFILE', None)
            self.assertEqual(cpu_policy.inference_threads(), 2)

    def test_windows_priority_is_used_only_when_nice_does_not_exist(self):
        with patch.dict(os.environ, {'GROVE_BACKGROUND_NICE': '10'}, clear=False), \
             patch('cpu_policy.os.nice', side_effect=AttributeError('no nice')) as nice, \
             patch('cpu_policy.windows_priority', return_value=True) as windows:
            cpu_policy.lower_background_priority()
            nice.assert_called_once_with(10)
            windows.assert_called_once_with(10)

    def test_posix_nice_failure_does_not_fall_through_to_windows(self):
        # A restricted host raises OSError; that is not Windows.
        with patch('cpu_policy.os.nice', side_effect=OSError('denied')), \
             patch('cpu_policy.windows_priority') as windows:
            cpu_policy.lower_background_priority()  # must not raise
            windows.assert_not_called()

    def test_zero_increment_changes_nothing(self):
        with patch.dict(os.environ, {'GROVE_BACKGROUND_NICE': '0'}, clear=False), \
             patch('cpu_policy.os.nice') as nice, \
             patch('cpu_policy.windows_priority') as windows:
            cpu_policy.lower_background_priority()
            nice.assert_not_called()
            windows.assert_not_called()

    def test_windows_priority_is_unavailable_elsewhere(self):
        # On a non-Windows host the call must report failure, never raise.
        if os.name == 'nt':
            self.skipTest('POSIX behaviour only')
        self.assertFalse(cpu_policy.windows_priority(10))


class DashboardGate(unittest.TestCase):
    def test_autonomy_gate_combines_profile_and_operator_choice(self):
        with patch.object(dashboard.pi_zero, 'enabled', return_value=False), \
             patch.object(dashboard.low_power, 'autonomy_allowed', return_value=True):
            self.assertTrue(dashboard.autonomy_enabled())
        with patch.object(dashboard.pi_zero, 'enabled', return_value=False), \
             patch.object(dashboard.low_power, 'autonomy_allowed', return_value=False):
            self.assertFalse(dashboard.autonomy_enabled())
        with patch.object(dashboard.pi_zero, 'enabled', return_value=True), \
             patch.object(dashboard.low_power, 'autonomy_allowed', return_value=True):
            self.assertFalse(dashboard.autonomy_enabled(), 'a Zero W never runs them')

    def test_a_saturated_server_answers_503_instead_of_dropping_the_socket(self):
        server = object.__new__(dashboard.BoundedHTTPServer)
        server.slots = Mock()
        server.slots.acquire.return_value = False
        server.shutdown_request = Mock()
        request = Mock()
        with patch.object(dashboard.BoundedHTTPServer, 'process_request_thread') as thread:
            server.process_request(request, ('127.0.0.1', 1234))
            thread.assert_not_called()
        body = request.sendall.call_args.args[0]
        self.assertTrue(body.startswith(b'HTTP/1.0 503'), body[:40])
        self.assertIn(b'Retry-After: 2', body)
        self.assertIn(b'"code":"busy"', body)
        server.shutdown_request.assert_called_once_with(request)

    def test_a_freed_slot_still_serves_normally(self):
        server = object.__new__(dashboard.BoundedHTTPServer)
        server.slots = Mock()
        server.slots.acquire.return_value = True
        server.shutdown_request = Mock()
        request = Mock()
        with patch('socketserver.ThreadingMixIn.process_request') as mixed:
            server.process_request(request, ('127.0.0.1', 1234))
            mixed.assert_called_once_with(request, ('127.0.0.1', 1234))
        self.assertFalse(request.sendall.called)
        server.slots.release.assert_not_called()  # the handler thread releases it


class WindowsMemory(unittest.TestCase):
    def test_proc_meminfo_is_preferred(self):
        with patch.object(Path, 'read_text',
                          return_value='MemTotal: 16777216 kB\nMemAvailable: 8388608 kB\n'):
            self.assertEqual(memory_policy.host_memory(),
                             {'MemTotal': 16384, 'MemAvailable': 8192})

    def test_windows_api_is_used_when_proc_is_unavailable(self):
        with patch.object(Path, 'read_text', side_effect=OSError('no /proc')), \
             patch.object(memory_policy, 'windows_memory',
                          return_value={'MemTotal': 16384, 'MemAvailable': 9000}):
            self.assertEqual(memory_policy.host_memory(),
                             {'MemTotal': 16384, 'MemAvailable': 9000})

    def test_no_platform_report_returns_empty_not_a_guess(self):
        with patch.object(Path, 'read_text', side_effect=OSError('no /proc')), \
             patch.object(memory_policy, 'windows_memory', return_value={}):
            self.assertEqual(memory_policy.host_memory(), {})

    def test_hardware_report_exposes_both_memories_and_the_profile(self):
        with patch.object(Path, 'read_text',
                          return_value='MemTotal: 16777216 kB\nMemAvailable: 8388608 kB\n'):
            result = hardware.report()
        self.assertEqual(result['memory_mib']['MemTotal'], 16384)
        self.assertEqual(result['host_memory_mib']['MemTotal'], 16384)
        self.assertIn('enabled', result['low_power'])
        self.assertIn('name', result['profile'])


def slow_report(**host):
    base = dict(cpus=2, memory={'MemTotal': 4096, 'MemAvailable': 2000}, disk=64 * 1024 * MIB)
    base.update(host)
    return dict(
        host=dict(available_cpus=base['cpus'], inference_threads=base['cpus'] - 1,
                  memory_mib=base['memory'], disk_free_bytes=base['disk'],
                  cpu_count=base['cpus'], platform=sys.platform),
        grove=dict(low_power=dict(enabled=False), environment={}, profile={}),
        models=dict(count=3, decoder='grove.exe' if os.name == 'nt' else 'grove',
                    largest=[dict(name='Grove-Plus-v0.4.grove', bytes=5 * MIB)]),
        state=dict(exists=True, bytes=1024, jobs={}, logs=[]),
        autonomy=dict(allowed=True, settings=dict(enabled=True, idle_seconds=300), scheduler=None),
        ollama=dict(listening=False, port=11434),
        processes=[],
    )


class DoctorRecommendations(unittest.TestCase):
    def keys(self, report):
        return [item['key'] for item in grove_doctor.recommend(report)]

    def test_a_small_machine_is_offered_the_single_profile_switch(self):
        keys = self.keys(slow_report())
        self.assertIn('low_power', keys)
        # The profile already contains these, so they are not repeated.
        self.assertNotIn('autonomy', keys)
        self.assertNotIn('idle_release', keys)
        self.assertNotIn('threads', keys)

    def test_a_large_machine_gets_the_individual_lines_instead(self):
        keys = self.keys(slow_report(cpus=16, memory={'MemTotal': 32768, 'MemAvailable': 30000}))
        self.assertNotIn('low_power', keys)
        self.assertIn('autonomy', keys)
        self.assertIn('idle_release', keys)

    def test_the_profile_is_not_suggested_twice(self):
        report = slow_report()
        # An enabled profile resolves these from the environment it set.
        report['grove']['low_power'] = dict(enabled=True, autonomy=False,
                                            model_idle_seconds='300')
        keys = self.keys(report)
        self.assertNotIn('low_power', keys)
        self.assertNotIn('autonomy', keys, 'idle jobs are already off in this report')

    def test_a_missing_decoder_and_a_full_disk_are_reported(self):
        report = slow_report(disk=512 * MIB)
        report['models']['decoder'] = None
        keys = self.keys(report)
        self.assertIn('disk', keys)
        if sys.platform.startswith('win'):
            self.assertIn('no_decoder', keys)

    def test_two_dashboards_and_a_second_runtime_are_flagged(self):
        report = slow_report()
        report['processes'] = [dict(pid=1, command='python3 dashboard.py'),
                               dict(pid=2, command='python3 dashboard.py')]
        report['ollama'] = dict(listening=True, port=11434)
        keys = self.keys(report)
        self.assertIn('resident', keys)
        self.assertIn('ollama', keys)

    def test_every_message_is_present_in_the_catalogue(self):
        keys = self.keys(slow_report())
        for key in keys:
            self.assertIn(key, grove_doctor.RECOMMENDATIONS)


class DoctorCommand(unittest.TestCase):
    def run_doctor(self, *arguments):
        return subprocess.run([sys.executable, '-B', str(ROOT / 'grove_doctor.py'), *arguments],
                              capture_output=True, text=True, timeout=120, cwd=ROOT)

    def test_json_report_is_complete_and_does_not_write_anything(self):
        with TemporaryDirectory() as folder:
            before = sorted(os.listdir(folder))
            result = self.run_doctor('--json', '--no-probe', '--data', folder)
            self.assertEqual(result.returncode, 0, result.stderr)
            data = json.loads(result.stdout)
            self.assertEqual(sorted(os.listdir(folder)), before, 'the doctor writes nothing')
        for key in ('host', 'grove', 'models', 'state', 'autonomy', 'recommendations'):
            self.assertIn(key, data)
        self.assertIn('available_cpus', data['host'])
        self.assertIn('memory_mib', data['host'])
        self.assertIsInstance(data['recommendations'], list)

    def test_the_human_report_names_the_profile(self):
        result = self.run_doctor('--no-probe')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Grove doctor', result.stdout)
        self.assertIn('profile', result.stdout)
        self.assertEqual(result.stdout, result.stdout.encode('ascii', 'replace').decode('ascii'),
                         'the report must print on a legacy console too')


class NativeThreadBudget(unittest.TestCase):
    """The decoder honours GROVE_INFERENCE_THREADS without changing its output."""

    binary = ROOT / 'grove'

    def setUp(self):
        if not os.access(self.binary, os.X_OK):
            self.skipTest('build the native decoder first (sh install.sh)')
        if not (ROOT / 'models/Grove-Micro-v0.4.grove').is_file():
            self.skipTest('no bundled model to decode')

    def decode(self, threads=None):
        environment = dict(os.environ)
        environment.pop('GROVE_INFERENCE_THREADS', None)
        if threads is not None:
            environment['GROVE_INFERENCE_THREADS'] = str(threads)
        result = subprocess.run([str(self.binary), 'models/Grove-Micro-v0.4.grove',
                                 'hello there', '24'], cwd=ROOT, env=environment,
                                capture_output=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_the_budget_is_bounded_and_does_not_change_the_text(self):
        reference = self.decode()
        for threads in (1, 2, 4, 64, 0, 65, -3, 'oops'):
            with self.subTest(threads=threads):
                self.assertEqual(self.decode(threads), reference,
                                 'thread count must not change decoded bytes')


class Shipping(unittest.TestCase):
    def test_the_profile_and_doctor_are_reachable_from_the_dashboard(self):
        # A release archive follows real imports from dashboard.py, so both
        # must be imported (or listed as entry points) to ship.
        source = (ROOT / 'dashboard.py').read_text()
        self.assertIn('import low_power', source)
        self.assertIn('autonomy_enabled()', source)
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            'release_builder', ROOT / 'ai-model-deliverables/packaging/build_release.py')
        builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(builder)
        self.assertIn('grove_doctor', builder.ENTRY_POINTS)
        names = {name for _, name in builder.release_files(ROOT)}
        for required in ('low_power.py', 'grove_doctor.py', 'memory_policy.py', 'docs/LOW_POWER.md', 'releases/v0.9/qwen.json'):
            self.assertIn(required, names)

    def test_the_windows_decoder_is_built_optimised_like_the_linux_one(self):
        workflow = (ROOT / '.github/workflows/build-installers.yml').read_text()
        step = workflow.split('Build the Windows decoder', 1)[1].split('Build and test', 1)[0]
        commands = [line for line in step.splitlines()
                    if 'grove.cpp' in line and 'gxx' in line and not line.strip().startswith('#')]
        self.assertEqual(len(commands), 1, commands)
        self.assertIn('-O3', commands[0], 'the Windows decoder should match install.sh')
        self.assertNotIn('-O2', commands[0])
        install = (ROOT / 'install.sh').read_text()
        self.assertIn('-O3', install)

    def test_windows_launchers_exist_and_set_the_profile(self):
        folder = ROOT / 'ai-model-deliverables/packaging/windows'
        low = (folder / 'Grove (low power).cmd').read_text()
        self.assertIn('GROVE_PROFILE=laptop', low)
        self.assertIn('call "%~dp0Grove.cmd"', low)
        doctor = (folder / 'Grove doctor.cmd').read_text()
        self.assertIn('grove_doctor.py', doctor)
        base = (folder / 'Grove.cmd').read_text()
        self.assertIn('grove-local.cmd', base, 'per-machine settings survive upgrades')
        # The app launcher reuses Grove.cmd with GROVE_APP set: the dashboard
        # opens in an Edge/Chrome --app window on a clean Grove-only profile,
        # falling back to the default browser when neither is installed.
        app = (folder / 'Grove app.cmd').read_text()
        self.assertIn('GROVE_APP=1', app)
        self.assertIn('call "%~dp0Grove.cmd"', app)
        self.assertIn('--app=http://127.0.0.1:8080/', base)
        self.assertIn('--user-data-dir=', base)
        self.assertIn('msedge.exe', base)
        self.assertIn('chrome.exe', base)
        self.assertIn('start "" http://127.0.0.1:8080/', base,
                      'the default-browser path stays as the fallback')
        self.assertIn('opening the default browser instead', base)
        self.assertLess(base.index('--app=http://127.0.0.1:8080/'),
                        base.index('dashboard.py'),
                        'the window opens before the foreground server starts')
        for name in ('Grove (low power).cmd', 'Grove app.cmd', 'Grove doctor.cmd'):
            self.assertIn(name, (folder / 'grove.iss').read_text())
            self.assertIn(name, (folder / 'build-windows.ps1').read_text())

    def test_windows_installer_bundles_embedded_gguf_chat(self):
        # Chat must work with no Ollama installed: the Windows build installs
        # the pinned llama.cpp runtime and downloads the sha256-verified
        # Qwen3-0.6B GGUF (fetch09) that discover() registers.
        script = (ROOT / 'ai-model-deliverables/packaging/windows/build-windows.ps1').read_text()
        self.assertIn('llama_cpp_python-0.3.19-cp311-cp311-win_amd64.whl', script)
        self.assertIn('$staging\\app\\fetch09.py', script)
        self.assertIn('registry.npmjs.org', script)
        smoke = (ROOT / 'ai-model-deliverables/packaging/windows_native_smoke.py').read_text()
        self.assertIn('Qwen3-0.6B-Q4_K_M.gguf', smoke)
        self.assertIn('import llama_cpp', smoke)


class TightTier(unittest.TestCase):
    """pi5-4gb: a Pi 5 with 4 GB total and only ~2 GiB free."""

    def setUp(self):
        self.environment = patch.dict(os.environ, {}, clear=False)
        self.environment.start()
        self.addCleanup(self.environment.stop)
        for key in ('GROVE_PROFILE', 'GROVE_IDLE_AUTONOMY', *low_power.ENV_DEFAULTS,
                    *low_power.TIGHT_ENV_DEFAULTS):
            os.environ.pop(key, None)
        os.environ['GROVE_PROFILE'] = 'pi5-4gb'

    def test_aliases_enable_both_tiers_and_name_the_profile(self):
        for value in ('pi5-4gb', 'PI5-4GB', 'pi5-4g', 'pi5-tight', 'tight'):
            with self.subTest(value=value), patch.dict(os.environ, {'GROVE_PROFILE': value}):
                self.assertTrue(low_power.tight())
                self.assertTrue(low_power.enabled())
                self.assertEqual(low_power.profile()['name'], 'pi5-4gb')
                self.assertTrue(low_power.profile()['tight'])

    def test_configure_applies_tight_defaults_over_laptop_defaults(self):
        os.environ.pop('GROVE_GGUF_MEMORY_MIB', None)
        low_power.configure()
        self.assertNotIn('GROVE_GGUF_MEMORY_MIB', os.environ,
                         'the GGUF cap is dynamic (tight_gguf_cap_mib), not a static env default')
        self.assertEqual(os.environ['GROVE_DISABLE_BROWSER'], '1')
        self.assertNotIn('GROVE_IDLE_AUTONOMY', os.environ,
                         'autonomy stays on under tight; per-model RAM '
                         'admission (tight floors) gates what may run')
        self.assertTrue(low_power.autonomy_allowed())
        self.assertEqual(os.environ['GROVE_MODEL_IDLE_SECONDS'], '600',
                         'tight idle release (10 min) wins over the laptop 300')
        self.assertEqual(os.environ['GROVE_HTTP_SLOTS'], '4')
        self.assertEqual(os.environ['GROVE_INFERENCE_THREADS'], '1')
        self.assertEqual(os.environ['GROVE_OLLAMA_KEEP_ALIVE'], '5m')
        self.assertEqual(os.environ['GROVE_IDLE_TEST_WORKERS'], '1',
                         'tight tier defaults idle test offload on (no-op without an enrolled worker)')
        self.assertEqual(os.environ['GROVE_GGUF_CACHE_TYPE'], 'q8_0')

    def test_operator_values_win_over_tight_defaults(self):
        os.environ['GROVE_GGUF_MEMORY_MIB'] = '512'
        os.environ['GROVE_DISABLE_BROWSER'] = '0'
        os.environ['GROVE_IDLE_AUTONOMY'] = '1'
        low_power.configure()
        self.assertEqual(os.environ['GROVE_GGUF_MEMORY_MIB'], '512')
        self.assertEqual(os.environ['GROVE_DISABLE_BROWSER'], '0')
        self.assertEqual(os.environ['GROVE_IDLE_AUTONOMY'], '1')

    def test_laptop_tier_sets_no_tight_defaults(self):
        os.environ['GROVE_PROFILE'] = 'laptop'
        low_power.configure()
        for key in low_power.TIGHT_ENV_DEFAULTS:
            if key == 'GROVE_MODEL_IDLE_SECONDS':
                continue  # shared key: laptop value 300 applies
            self.assertNotIn(key, os.environ, key)
        self.assertEqual(os.environ['GROVE_MODEL_IDLE_SECONDS'], '300')

    def test_resolved_reports_tight_values_without_mutating(self):
        with patch.object(low_power, 'host_memory_mib',
                          return_value={'MemTotal': 4096, 'MemAvailable': 1200}):
            effective = low_power.resolved()
        self.assertEqual(effective['GROVE_GGUF_MEMORY_MIB'], '1024')
        self.assertEqual(effective['GROVE_MODEL_IDLE_SECONDS'], '600')
        self.assertEqual(effective['GROVE_IDLE_TEST_WORKERS'], '1')
        self.assertNotIn('GROVE_GGUF_MEMORY_MIB', os.environ)

    def test_gguf_memory_error_only_under_tight_and_only_when_oversized(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'model.gguf'
            path.write_bytes(b'x' * (100 * 1024 * 1024))
            tight_env = {'GROVE_PROFILE': 'pi5-4gb'}
            with patch.dict(os.environ, tight_env):
                with patch.object(low_power, 'host_memory_mib',
                                  return_value={'MemAvailable': 100}):
                    message = low_power.gguf_memory_error(path)
                    self.assertIn('three quarters of free RAM', message)
                with patch.object(low_power, 'host_memory_mib',
                                  return_value={'MemAvailable': 100000}):
                    self.assertIsNone(low_power.gguf_memory_error(path))
            with patch.dict(os.environ, {'GROVE_PROFILE': 'laptop'}):
                with patch.object(low_power, 'host_memory_mib',
                                  return_value={'MemAvailable': 100}):
                    self.assertIsNone(low_power.gguf_memory_error(path),
                                      'the laptop tier never refuses a model')

    def test_gguf_worker_memory_default_follows_the_profile(self):
        import gguf_worker
        with patch.dict(os.environ, {'GROVE_PROFILE': 'pi5-4gb'}):
            os.environ.pop('GROVE_GGUF_MEMORY_MIB', None)
            with patch.object(low_power, 'host_memory_mib',
                              return_value={'MemAvailable': 1200}):
                self.assertEqual(gguf_worker.default_memory_mib(), 1024)
            with patch.object(low_power, 'host_memory_mib',
                              return_value={'MemAvailable': 3000}):
                self.assertEqual(gguf_worker.default_memory_mib(), 2048,
                                 'Lite-class free RAM earns the full cap')
        with patch.dict(os.environ, {'GROVE_PROFILE': 'laptop'}):
            os.environ.pop('GROVE_GGUF_MEMORY_MIB', None)
            self.assertEqual(gguf_worker.default_memory_mib(), 2048)
        with patch.dict(os.environ, {'GROVE_GGUF_MEMORY_MIB': '512'}):
            self.assertEqual(gguf_worker.default_memory_mib(), 512)
        for bad in ('junk', '64', '99999'):
            with patch.dict(os.environ, {'GROVE_GGUF_MEMORY_MIB': bad}):
                self.assertEqual(gguf_worker.default_memory_mib(), 2048, bad)

    def test_kv_cache_type_resolution(self):
        import gguf_worker
        with patch.dict(os.environ, {'GROVE_PROFILE': 'pi5-4gb'}):
            os.environ.pop('GROVE_GGUF_CACHE_TYPE', None)
            self.assertEqual(gguf_worker._kv_cache_type(), 'q8_0')
        with patch.dict(os.environ, {'GROVE_PROFILE': 'laptop'}):
            os.environ.pop('GROVE_GGUF_CACHE_TYPE', None)
            self.assertIsNone(gguf_worker._kv_cache_type(),
                              'fp16 KV stays the default off the tight tier')
        with patch.dict(os.environ, {'GROVE_GGUF_CACHE_TYPE': 'Q4_0'}):
            self.assertEqual(gguf_worker._kv_cache_type(), 'q4_0')
        with patch.dict(os.environ, {'GROVE_GGUF_CACHE_TYPE': 'banana'}):
            self.assertIsNone(gguf_worker._kv_cache_type(),
                              'an unknown value is ignored, never fatal')

    def test_managed_ollama_tight_env(self):
        import grove_ollama
        with patch.dict(os.environ, {'GROVE_PROFILE': 'pi5-4gb'}):
            env = grove_ollama._apply_tight_env({})
            self.assertEqual(env['OLLAMA_KV_CACHE_TYPE'], 'q8_0')
            env = grove_ollama._apply_tight_env({'OLLAMA_KV_CACHE_TYPE': 'f16'})
            self.assertEqual(env['OLLAMA_KV_CACHE_TYPE'], 'f16', 'operator wins')
        with patch.dict(os.environ, {'GROVE_PROFILE': 'laptop'}):
            self.assertNotIn('OLLAMA_KV_CACHE_TYPE', grove_ollama._apply_tight_env({}))

    def test_browser_automation_gate(self):
        import browser_access
        with patch.dict(os.environ, {'GROVE_DISABLE_BROWSER': '1'}):
            self.assertTrue(browser_access.browser_disabled())
            with self.assertRaises(ValueError) as caught:
                browser_access.automate('http://127.0.0.1:9/', local=True)
            self.assertIn('disabled', str(caught.exception))
        with patch.dict(os.environ, {'GROVE_DISABLE_BROWSER': '0'}):
            self.assertFalse(browser_access.browser_disabled())

    def test_doctor_suggests_the_tight_tier_for_a_4gb_host(self):
        report = slow_report()
        command = [item['command'] for item in grove_doctor.recommend(report)
                   if item['key'] == 'low_power'][0]
        self.assertIn('GROVE_PROFILE=pi5-4gb', command)
        big = slow_report(cpus=4, memory={'MemTotal': 16384, 'MemAvailable': 9000})
        command = [item['command'] for item in grove_doctor.recommend(big)
                   if item['key'] == 'low_power'][0]
        self.assertIn('GROVE_PROFILE=laptop', command)

    def test_suggestion_names_the_tier_for_small_total_ram(self):
        with patch.object(low_power, 'enabled', return_value=False), \
             patch.object(low_power, 'modest', return_value=True), \
             patch.object(low_power, 'host_memory_mib', return_value={'MemTotal': 4000}):
            self.assertIn('GROVE_PROFILE=pi5-4gb', low_power.suggestion())
        with patch.object(low_power, 'enabled', return_value=False), \
             patch.object(low_power, 'modest', return_value=True), \
             patch.object(low_power, 'host_memory_mib', return_value={'MemTotal': 16384}):
            self.assertIn('GROVE_PROFILE=laptop', low_power.suggestion())


if __name__ == '__main__':
    unittest.main()


class AutoTight(unittest.TestCase):
    """Small ARM hosts engage pi5-4gb without an env var."""

    def _auto(self, machine, memory):
        with patch.dict(os.environ, {}, clear=True), \
             patch.object(low_power.platform, 'machine', return_value=machine), \
             patch.object(low_power, 'host_memory_mib', return_value=memory):
            return low_power.tight(), low_power.enabled(), low_power.profile()['name']

    def test_small_arm_host_auto_engages_tight(self):
        tight, enabled, name = self._auto('aarch64', {'MemTotal': 4096, 'MemAvailable': 3000})
        self.assertTrue(tight)
        self.assertTrue(enabled)
        self.assertEqual(name, 'pi5-4gb')

    def test_bigger_arm_host_stays_default(self):
        tight, enabled, _name = self._auto('aarch64', {'MemTotal': 16384})
        self.assertFalse(tight)
        self.assertFalse(enabled)

    def test_small_x86_host_is_not_auto_tight(self):
        tight, _enabled, _name = self._auto('x86_64', {'MemTotal': 4096})
        self.assertFalse(tight)

    def test_explicit_default_opts_out_on_pi(self):
        with patch.dict(os.environ, {'GROVE_PROFILE': 'default'}), \
             patch.object(low_power.platform, 'machine', return_value='aarch64'), \
             patch.object(low_power, 'host_memory_mib', return_value={'MemTotal': 4096}):
            self.assertFalse(low_power.tight())
            self.assertFalse(low_power.enabled())

    def test_explicit_laptop_is_not_tightened(self):
        with patch.dict(os.environ, {'GROVE_PROFILE': 'laptop'}), \
             patch.object(low_power.platform, 'machine', return_value='aarch64'), \
             patch.object(low_power, 'host_memory_mib', return_value={'MemTotal': 4096}):
            self.assertFalse(low_power.tight())
            self.assertTrue(low_power.enabled())

    def test_gguf_cap_scales_with_free_ram(self):
        self.assertEqual(low_power.tight_gguf_cap_mib(3000), 2048)
        self.assertEqual(low_power.tight_gguf_cap_mib(2000), 1536)
        self.assertEqual(low_power.tight_gguf_cap_mib(1000), 1024)
        with patch.object(low_power, 'host_memory_mib', return_value={}):
            self.assertEqual(low_power.tight_gguf_cap_mib(), 1024)
