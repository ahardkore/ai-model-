"""Hailo AI HAT detection, Ollama endpoint switch, and doctor wiring.

The detection helpers are pure or built on stdlib probes, so they can be
tested without a Pi or a Hailo chip. The hardware probe is patched per test
rather than touching /sys or the PCI bus. Run alongside the other suite:

    python -m unittest tests.test_hailo_hat -v
"""
import json
import os
import unittest
from unittest.mock import patch

import hailo_hat
import grove_doctor


class HailoTest(unittest.TestCase):
    """Clears the cached hardware probe and endpoint/autonomy env between tests.

    ``detect`` is ``lru_cache``d, so a probe patched in one test must be
    cleared before the next, and env vars leak across tests otherwise.
    ``GROVE_PROFILE``/``GROVE_IDLE_AUTONOMY`` are cleared too: they feed
    the autonomous-mode gate ``hailo_hat.autonomy_allowed()`` delegates to
    in ``low_power``/``pi_zero``, and a developer shell that exported them
    must not change what these tests assert.
    """

    ENV_KEYS = ('GROVE_HAILO', 'GROVE_HAILO_LLM', 'GROVE_OLLAMA_HOST',
                'GROVE_OLLAMA_PORT', 'GROVE_PROFILE', 'GROVE_IDLE_AUTONOMY')

    def setUp(self):
        for key in self.ENV_KEYS:
            os.environ.pop(key, None)
        hailo_hat.detect.cache_clear()

    def tearDown(self):
        for key in self.ENV_KEYS:
            os.environ.pop(key, None)
        hailo_hat.detect.cache_clear()

    def probe(self, arch=None, dev=False, pci=False):
        return patch.multiple(hailo_hat, _hailortcli_arch=lambda: arch,
                              _device_present=lambda: dev, _pci_present=lambda: pci)


class ParseArch(HailoTest):
    def test_known_chips(self):
        self.assertEqual(hailo_hat.parse_hailo_arch('Device architecture: HAILO10H'), 'hailo-10h')
        self.assertEqual(hailo_hat.parse_hailo_arch('hailo-8l'), 'hailo-8l')
        self.assertEqual(hailo_hat.parse_hailo_arch('Hailo-8'), 'hailo-8')
        self.assertEqual(hailo_hat.parse_hailo_arch('hailo10'), 'hailo-10h')

    def test_8l_not_misread_as_8(self):
        self.assertEqual(hailo_hat.parse_hailo_arch('Hailo 8L accelerator'), 'hailo-8l')

    def test_missing(self):
        for value in ('', None, 'no chip here', 'RAID controller 0x1ee4 unknown'):
            self.assertIsNone(hailo_hat.parse_hailo_arch(value))


class Detect(HailoTest):
    def test_no_chip(self):
        with self.probe():
            self.assertEqual(hailo_hat.detect(),
                             {'present': False, 'arch': None, 'source': None})
            self.assertFalse(hailo_hat.enabled())

    def test_from_pci_unidentified(self):
        with self.probe(dev=False, pci=True):
            found = hailo_hat.detect()
            self.assertTrue(found['present'])
            self.assertEqual(found['source'], 'pci')
            self.assertTrue(hailo_hat.enabled())
            # Vision is assumed, but an unknown chip must not claim LLM support.
            self.assertFalse(hailo_hat.profile()['llm_capable'])

    def test_pci_vendor_id_is_1e60(self):
        # Corrected from the earlier 0x1ee4 mistake: the real Hailo vendor id.
        self.assertEqual(hailo_hat.HAILO_PCI_VENDOR, '0x1e60')
        self.assertEqual(hailo_hat.HAILO_PCI_DEVICES['45c4'], 'hailo-10h')
        self.assertEqual(hailo_hat.HAILO_PCI_DEVICES['2864'], 'hailo-8')

    def test_pci_device_id_selects_arch(self):
        with patch.multiple(hailo_hat, _hailortcli_arch=lambda: None,
                            _device_present=lambda: False, _pci_present=lambda: True,
                            _pci_arch=lambda: 'hailo-10h'):
            found = hailo_hat.detect()
            self.assertEqual(found, {'present': True, 'arch': 'hailo-10h', 'source': 'pci'})
            profile = hailo_hat.profile()
            self.assertTrue(profile['present'] and profile['llm_capable'])

    def test_device_node_reads_pci_arch(self):
        with patch.multiple(hailo_hat, _hailortcli_arch=lambda: None,
                            _device_present=lambda: True, _pci_present=lambda: True,
                            _pci_arch=lambda: 'hailo-8'):
            found = hailo_hat.detect()
            self.assertEqual(found['source'], '/dev/hailo')
            self.assertEqual(found['arch'], 'hailo-8')
            self.assertFalse(hailo_hat.profile()['llm_capable'])

    def test_from_hailortcli(self):
        with self.probe(arch='hailo-10h'):
            found = hailo_hat.detect()
            self.assertEqual(found, {'present': True, 'arch': 'hailo-10h', 'source': 'hailortcli'})
            profile = hailo_hat.profile()
            self.assertTrue(profile['present'] and profile['llm_capable'] and profile['vision_capable'])
            self.assertEqual(profile['package'], 'hailo-h10-all')
            self.assertEqual(profile['onboard_ram_gib'], 8)


class Enabled(HailoTest):
    def probe_off(self):
        return self.probe(arch=None, dev=False, pci=False)

    def test_env_overrides(self):
        with self.probe_off():
            os.environ['GROVE_HAILO'] = 'off'
            self.assertFalse(hailo_hat.enabled())
            os.environ['GROVE_HAILO'] = 'on'
            self.assertTrue(hailo_hat.enabled(), '"run with the hat" on a CI box')

    def test_env_values(self):
        for value, expected in (('off', False), ('0', False), ('false', False),
                                ('no', False), ('disabled', False), ('on', True),
                                ('1', True), ('true', True), ('yes', True), ('hailo', True)):
            with self.subTest(value=value), self.probe_off(), patch.dict(os.environ, {'GROVE_HAILO': value}):
                self.assertEqual(hailo_hat.enabled(), expected)
        # unset / auto follows the (empty) probe -> False here.
        with self.probe_off():
            os.environ.pop('GROVE_HAILO', None)
            self.assertFalse(hailo_hat.enabled())


class OllamaEndpoint(HailoTest):
    def test_default(self):
        self.assertEqual(hailo_hat.ollama_endpoint(), ('127.0.0.1', 11434))

    def test_explicit_port(self):
        with patch.dict(os.environ, {'GROVE_OLLAMA_PORT': '8000'}):
            self.assertEqual(hailo_hat.ollama_endpoint(), ('127.0.0.1', 8000))

    def test_hailo_llm_switch_on_10h(self):
        with self.probe(arch='hailo-10h'), patch.dict(os.environ, {'GROVE_HAILO_LLM': '1'}):
            self.assertEqual(hailo_hat.ollama_endpoint(), ('127.0.0.1', 8000))
            self.assertTrue(hailo_hat.profile()['llm_requested'])

    def test_no_switch_on_vision_only(self):
        with self.probe(arch='hailo-8'), patch.dict(os.environ, {'GROVE_HAILO_LLM': '1'}):
            self.assertEqual(hailo_hat.ollama_endpoint(), ('127.0.0.1', 11434))

    def test_no_switch_without_request_or_autonomy(self):
        # No explicit request and autonomy switched off: upstream stays.
        with self.probe(arch='hailo-10h'), patch.dict(os.environ, {'GROVE_IDLE_AUTONOMY': '0'}):
            self.assertEqual(hailo_hat.ollama_endpoint(), ('127.0.0.1', 11434))
            profile = hailo_hat.profile()
            self.assertFalse(profile['llm_requested'])
            self.assertFalse(profile['llm_via_autonomy'])
            self.assertEqual(profile['llm_decision'], 'none')


class AutonomousLlm(HailoTest):
    """Autonomous mode may choose the 10H LLM itself; explicit choices win."""

    def test_gate_mirrors_dashboard_definition(self):
        # hailo_hat.autonomy_allowed() must stay identical to the dashboard
        # gate (low_power permission and never on a Pi Zero W) so there is
        # only one definition of "autonomous mode is on".
        import low_power
        import pi_zero
        for env in ({}, {'GROVE_IDLE_AUTONOMY': '0'}, {'GROVE_IDLE_AUTONOMY': '1'},
                    {'GROVE_PROFILE': 'pi5'}, {'GROVE_PROFILE': 'pi5', 'GROVE_IDLE_AUTONOMY': '1'},
                    {'GROVE_PROFILE': 'zero'}):
            with self.subTest(env=env), patch.dict(os.environ, env, clear=False):
                for key in self.ENV_KEYS:
                    if key not in env:
                        os.environ.pop(key, None)
                expected = not pi_zero.enabled() and low_power.autonomy_allowed()
                self.assertEqual(hailo_hat.autonomy_allowed(), expected)

    def test_autonomy_chooses_hat_on_plain_host(self):
        # Default profile: idle autonomy is allowed, so a fitted 10H is
        # chosen with no GROVE_HAILO_LLM flag at all.
        with self.probe(arch='hailo-10h'):
            self.assertEqual(hailo_hat.ollama_endpoint(), ('127.0.0.1', 8000))
            profile = hailo_hat.profile()
            self.assertTrue(profile['autonomy_allowed'])
            self.assertTrue(profile['llm_via_autonomy'])
            self.assertFalse(profile['llm_requested'])
            self.assertEqual(profile['llm_decision'], 'autonomy')

    def test_autonomy_off_via_env(self):
        with self.probe(arch='hailo-10h'), patch.dict(os.environ, {'GROVE_IDLE_AUTONOMY': '0'}):
            self.assertEqual(hailo_hat.ollama_endpoint(), ('127.0.0.1', 11434))
            self.assertFalse(hailo_hat.llm_via_autonomy())
            self.assertEqual(hailo_hat.llm_decision(), 'none')

    def test_autonomy_on_by_default_under_pi5_profile(self):
        # Autonomy is on by default under every profile, including the
        # recommended Pi 5 (laptop) one, so a fitted 10H is chosen there
        # with no extra flag. Only an explicit GROVE_IDLE_AUTONOMY=0
        # switches the autonomous choice off.
        with self.probe(arch='hailo-10h'), patch.dict(os.environ, {'GROVE_PROFILE': 'pi5'}):
            self.assertTrue(hailo_hat.autonomy_allowed())
            self.assertEqual(hailo_hat.ollama_endpoint(), ('127.0.0.1', 8000))
            self.assertEqual(hailo_hat.llm_decision(), 'autonomy')
        env = {'GROVE_PROFILE': 'pi5', 'GROVE_IDLE_AUTONOMY': '0'}
        with self.probe(arch='hailo-10h'), patch.dict(os.environ, env):
            self.assertFalse(hailo_hat.autonomy_allowed())
            self.assertEqual(hailo_hat.ollama_endpoint(), ('127.0.0.1', 11434))

    def test_autonomy_explicitly_on_under_pi5_profile(self):
        env = {'GROVE_PROFILE': 'pi5', 'GROVE_IDLE_AUTONOMY': '1'}
        with self.probe(arch='hailo-10h'), patch.dict(os.environ, env):
            self.assertTrue(hailo_hat.autonomy_allowed())
            self.assertEqual(hailo_hat.ollama_endpoint(), ('127.0.0.1', 8000))
            self.assertEqual(hailo_hat.llm_decision(), 'autonomy')

    def test_explicit_decline_vetoes_autonomy(self):
        for value in ('0', 'off', 'false'):
            with self.subTest(value=value), self.probe(arch='hailo-10h'), \
                    patch.dict(os.environ, {'GROVE_HAILO_LLM': value}):
                self.assertTrue(hailo_hat.llm_declined())
                self.assertFalse(hailo_hat.llm_via_autonomy())
                self.assertEqual(hailo_hat.ollama_endpoint(), ('127.0.0.1', 11434))

    def test_explicit_request_works_when_autonomy_off(self):
        env = {'GROVE_HAILO_LLM': '1', 'GROVE_IDLE_AUTONOMY': '0'}
        with self.probe(arch='hailo-10h'), patch.dict(os.environ, env):
            self.assertEqual(hailo_hat.ollama_endpoint(), ('127.0.0.1', 8000))
            self.assertEqual(hailo_hat.llm_decision(), 'operator')
            self.assertFalse(hailo_hat.llm_via_autonomy())

    def test_no_autonomy_switch_on_vision_only(self):
        with self.probe(arch='hailo-8'):
            self.assertTrue(hailo_hat.autonomy_allowed())
            self.assertFalse(hailo_hat.llm_via_autonomy())
            self.assertEqual(hailo_hat.ollama_endpoint(), ('127.0.0.1', 11434))

    def test_explicit_port_still_wins_over_autonomy(self):
        with self.probe(arch='hailo-10h'), patch.dict(os.environ, {'GROVE_OLLAMA_PORT': '11434'}):
            self.assertEqual(hailo_hat.ollama_endpoint(), ('127.0.0.1', 11434))
            self.assertEqual(hailo_hat.llm_decision(), 'explicit-port')

    def test_hat_disabled_disables_autonomy_path(self):
        with self.probe(arch='hailo-10h'), patch.dict(os.environ, {'GROVE_HAILO': 'off'}):
            self.assertFalse(hailo_hat.llm_capable())
            self.assertFalse(hailo_hat.llm_via_autonomy())
            self.assertEqual(hailo_hat.ollama_endpoint(), ('127.0.0.1', 11434))

    def test_auto_value_lets_autonomy_decide(self):
        with self.probe(arch='hailo-10h'), patch.dict(os.environ, {'GROVE_HAILO_LLM': 'auto'}):
            self.assertFalse(hailo_hat.llm_requested())
            self.assertFalse(hailo_hat.llm_declined())
            self.assertEqual(hailo_hat.ollama_endpoint(), ('127.0.0.1', 8000))


class ProfileSerialisable(unittest.TestCase):
    def test_json(self):
        with patch.multiple(hailo_hat, _hailortcli_arch=lambda: 'hailo-10h',
                            _device_present=lambda: False, _pci_present=lambda: False):
            data = hailo_hat.profile()
            json.dumps(data, sort_keys=True)  # must not raise
            for key in ('name', 'present', 'arch', 'tops', 'llm_capable',
                        'vision_capable', 'onboard_ram_gib', 'package',
                        'llm_requested', 'llm_declined', 'autonomy_allowed',
                        'llm_via_autonomy', 'llm_decision',
                        'ollama_host', 'ollama_port', 'note'):
                self.assertIn(key, data)


class DoctorWiring(unittest.TestCase):
    """grove_doctor surfaces the hat and suggests hailo-ollama when relevant."""

    def test_recommend_hailo_llm_when_10h_and_upstream(self):
        report = dict(grove=dict(hailo_hat=dict(present=True, enabled=True,
                                                 llm_capable=True, llm_requested=False),
                                 environment={}),
                      ollama=dict(listening=False), processes=[])
        items = grove_doctor.recommend(report)
        keys = [item['key'] for item in items]
        self.assertIn('hailo_llm', keys)
        self.assertEqual(items[keys.index('hailo_llm')]['command'], 'GROVE_OLLAMA_PORT=8000')

    def test_recommend_quiet_when_already_requested(self):
        report = dict(grove=dict(hailo_hat=dict(present=True, enabled=True,
                                                 llm_capable=True, llm_requested=True),
                                 environment={'GROVE_OLLAMA_PORT': '8000'}),
                      ollama=dict(listening=False), processes=[])
        self.assertNotIn('hailo_llm',
                         [item['key'] for item in grove_doctor.recommend(report)])

    def test_recommend_quiet_when_autonomy_chose_hat(self):
        # Autonomy already routed chat to hailo-ollama; suggesting the
        # explicit port switch on top would be redundant noise.
        report = dict(grove=dict(hailo_hat=dict(present=True, enabled=True,
                                                 llm_capable=True, llm_requested=False,
                                                 llm_via_autonomy=True,
                                                 llm_decision='autonomy',
                                                 ollama_port=8000),
                                 environment={}),
                      ollama=dict(listening=False), processes=[])
        self.assertNotIn('hailo_llm',
                         [item['key'] for item in grove_doctor.recommend(report)])

    def test_recommend_quiet_when_operator_declined(self):
        # GROVE_HAILO_LLM=0 is a veto autonomy must respect; the doctor
        # must not nag the operator to override their own decline.
        report = dict(grove=dict(hailo_hat=dict(present=True, enabled=True,
                                                 llm_capable=True, llm_requested=False,
                                                 llm_declined=True),
                                 environment={}),
                      ollama=dict(listening=False), processes=[])
        self.assertNotIn('hailo_llm',
                         [item['key'] for item in grove_doctor.recommend(report)])

    def test_recommend_quiet_on_vision_only_hat(self):
        report = dict(grove=dict(hailo_hat=dict(present=True, enabled=True,
                                                 llm_capable=False, llm_requested=False),
                                 environment={}),
                      ollama=dict(listening=False), processes=[])
        self.assertNotIn('hailo_llm',
                         [item['key'] for item in grove_doctor.recommend(report)])

    def test_summary_shows_fitted_hat(self):
        report = dict(
            host=dict(platform='linux', python='3.11', cpu_count=4,
                      available_cpus=4, inference_threads=1, memory_mib={'MemTotal': 4096},
                      load_average=None, cpu_percent=None),
            grove=dict(low_power=dict(name='default', enabled=False),
                       profile=dict(name='default'),
                       hailo_hat=dict(present=True, name='Hailo-10H', arch='hailo-10h',
                                      enabled=True, llm_capable=True, package='hailo-h10-all')),
            autonomy=dict(allowed=False), models=dict(count=0, decoder=None),
            state=dict(exists=False, bytes=0), processes=[], ollama=dict(listening=False))
        text = '\n'.join(grove_doctor.summary(report))
        self.assertIn('ai hat', text)
        self.assertIn('Hailo-10H', text)
        self.assertIn('hailo-h10-all', text)

    def test_summary_shows_autonomous_decision(self):
        report = dict(
            host=dict(platform='linux', python='3.11', cpu_count=4,
                      available_cpus=4, inference_threads=1, memory_mib={'MemTotal': 4096},
                      load_average=None, cpu_percent=None),
            grove=dict(low_power=dict(name='default', enabled=False),
                       profile=dict(name='default'),
                       hailo_hat=dict(present=True, name='Hailo-10H', arch='hailo-10h',
                                      enabled=True, llm_capable=True, package='hailo-h10-all',
                                      llm_via_autonomy=True, llm_decision='autonomy',
                                      ollama_port=8000)),
            autonomy=dict(allowed=True), models=dict(count=0, decoder=None),
            state=dict(exists=False, bytes=0), processes=[], ollama=dict(listening=False))
        text = '\n'.join(grove_doctor.summary(report))
        self.assertIn('autonomous decision', text)
        self.assertIn('8000', text)


if __name__ == '__main__':
    unittest.main()
