"""Host audit + deterministic performance-parameter auto-tuning."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import system_tuning
from system_tuning import apply, audit, recommend, recommended_context, recommended_repetitions


def sensed_audit(total=32768, cores=8, hailo=False):
    return dict(memory_mib={'total': total, 'available': total // 2},
                available_cores=cores, cores=cores,
                hailo={'llm_capable': hailo})


class Recommendations(unittest.TestCase):
    def test_context_sizes_to_ram(self):
        self.assertEqual(recommended_context(1024), 2048)
        self.assertEqual(recommended_context(3072), 4096)
        self.assertEqual(recommended_context(4096), 8192)
        # Capped at the adapter default: larger contexts only inflate the
        # server KV cache (see system_tuning.recommended_context).
        self.assertEqual(recommended_context(8192), 8192)
        self.assertEqual(recommended_context(65536), 8192)
        self.assertIsNone(recommended_context(None))
        self.assertIsNone(recommended_context('lots'))

    def test_tight_tier_caps_context_at_2048(self):
        import low_power
        with patch.dict(os.environ, {'GROVE_PROFILE': 'pi5-4gb'}), \
             patch.object(low_power, 'host_memory_mib', return_value={'MemAvailable': 1800}):
            self.assertEqual(recommended_context(4096), 2048)
            self.assertEqual(recommended_context(32768), 2048)
            # The Hailo raise still wins: its memory is the card's.
            self.assertEqual(recommended_context(4096, hailo_llm_capable=True), 16384)

    def test_tight_tier_allows_4096_when_ram_is_free(self):
        import low_power
        with patch.dict(os.environ, {'GROVE_PROFILE': 'pi5-4gb'}), \
             patch.object(low_power, 'host_memory_mib', return_value={'MemAvailable': 3000}):
            self.assertEqual(recommended_context(4096), 4096)
            self.assertEqual(recommended_context(32768), 4096)

    def test_hailo_10h_raises_floor(self):
        self.assertEqual(recommended_context(4096, hailo_llm_capable=True), 16384)

    def test_repetitions_size_to_host(self):
        self.assertEqual(recommended_repetitions(16, 32768), 5)
        self.assertEqual(recommended_repetitions(1, 1024), 2)
        self.assertEqual(recommended_repetitions(4, 8192), 3)
        self.assertEqual(recommended_repetitions(None, None), 3)

    def test_default_context_sized_to_host(self):
        # A small host sizes the unset (8192-default) context down; a large
        # host now leaves it at the cap, so no change is proposed there.
        changes = recommend(sensed_audit(total=3072), {}, {})
        by_key = {c['key']: c for c in changes}
        self.assertEqual(by_key['ollama_context']['to'], 4096)
        self.assertIsNone(by_key['ollama_context']['from'])
        self.assertNotIn('ollama_context',
                         {c['key'] for c in recommend(sensed_audit(), {}, {})})
        explicit = recommend(sensed_audit(total=3072), {'ollama_context': 2048}, {})
        ctx = [c for c in explicit if c['key'] == 'ollama_context']
        self.assertEqual(len(ctx), 1)
        self.assertEqual(ctx[0]['from'], 2048)
        self.assertEqual(ctx[0]['to'], 4096)

    def test_oversized_context_brought_back_to_ram_safe_size(self):
        changes = recommend(sensed_audit(total=4096, cores=4), {'ollama_context': 262144}, {})
        ctx = [c for c in changes if c['key'] == 'ollama_context']
        self.assertEqual(len(ctx), 1)
        self.assertEqual(ctx[0]['to'], 8192)

    def test_repetitions_sized_to_host(self):
        custom = recommend(sensed_audit(), {}, {'benchmark_repetitions': 4})
        rep = [c for c in custom if c['key'] == 'benchmark_repetitions']
        self.assertEqual(len(rep), 1)
        self.assertEqual(rep[0]['from'], 4)
        self.assertEqual(rep[0]['to'], 5)
        default = recommend(sensed_audit(), {}, {'benchmark_repetitions': 3})
        rep = [c for c in default if c['key'] == 'benchmark_repetitions']
        self.assertEqual(rep[0]['to'], 5)


class AuditAndApply(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        repo = Path(__file__).resolve().parents[1]
        for name in ('settings.json', 'improvement.json', 'commands.json'):
            (self.root/name).write_bytes((repo/name).read_bytes())
        hardware = dict(board='Test Board', architecture='aarch64', cores=8, available_cores=8,
                        memory_mib={'MemTotal': 32768, 'MemAvailable': 30000},
                        hailo_hat={'present': False, 'arch': None, 'llm_capable': False, 'ollama_port': 11434},
                        low_power={'name': 'default', 'enabled': False, 'modest_host': False})
        doctor = dict(host={}, grove={}, models={}, state={}, autonomy={})
        self.patches = [patch('hardware.report', return_value=hardware),
                        patch('grove_doctor.collect', return_value=doctor)]
        for patcher in self.patches:
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_audit_shape(self):
        report = audit(self.root)
        self.assertEqual(report['memory_mib']['total'], 32768)
        self.assertEqual(report['board'], 'Test Board')
        self.assertIn('recommendations', report)

    def test_apply_adjusts_and_logs(self):
        before = json.loads((self.root/'settings.json').read_text())
        # Diverge from the sensed host's 8192 target so a change is due.
        before['ollama_context'] = 4096
        (self.root/'settings.json').write_text(json.dumps(before, indent=2))
        result = apply(self.root)
        self.assertTrue(result['applied'])
        keys = {c['key'] for c in result['changes']}
        self.assertIn('ollama_context', keys)
        after = json.loads((self.root/'settings.json').read_text())
        self.assertEqual(after.get('ollama_context'), 8192)
        self.assertEqual(before.get('internet'), after.get('internet'))
        log = json.loads((self.root/'grove-data'/'improvement'/'system-tuning.json').read_text())
        self.assertTrue(log['applied'])
        self.assertEqual(system_tuning.status_summary(self.root).get('available'), True)
        again = apply(self.root)
        self.assertFalse(again['applied'])

    def test_explicit_owner_context_resized_and_logged(self):
        settings = json.loads((self.root/'settings.json').read_text())
        settings['ollama_context'] = 4096
        (self.root/'settings.json').write_text(json.dumps(settings, indent=2))
        result = apply(self.root)
        ctx = [c for c in result['changes'] if c['key'] == 'ollama_context']
        self.assertEqual(len(ctx), 1)
        self.assertEqual(ctx[0]['from'], 4096)
        self.assertEqual(json.loads((self.root/'settings.json').read_text())['ollama_context'], 8192)
        log = json.loads((self.root/'grove-data'/'improvement'/'system-tuning.json').read_text())
        self.assertTrue(any(c['key'] == 'ollama_context' for c in log['changes']))

    def test_autotune_disabled_by_plan(self):
        plan = json.loads((self.root/'improvement.json').read_text())
        plan['autotune'] = False
        (self.root/'improvement.json').write_text(json.dumps(plan, indent=2))
        result = apply(self.root)
        self.assertTrue(result['disabled'])
        self.assertFalse(result['applied'])
        self.assertNotIn('ollama_context', json.loads((self.root/'settings.json').read_text()))


class SystemDashboard(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        repo = Path(__file__).resolve().parents[1]
        for name in ('settings.json', 'improvement.json', 'commands.json'):
            (self.root/name).write_bytes((repo/name).read_bytes())

    def test_audit_action_reports_pending_changes_without_writing(self):
        from dashboard_system import handle_system
        hardware = dict(board='B', architecture='x86_64', cores=8, available_cores=8,
                        memory_mib={'MemTotal': 32768, 'MemAvailable': 30000},
                        hailo_hat={'present': False, 'arch': None, 'llm_capable': False, 'ollama_port': 11434},
                        low_power={'name': 'default', 'enabled': False, 'modest_host': False})
        with patch('hardware.report', return_value=hardware), \
                patch('grove_doctor.collect', return_value=dict(host={}, grove={}, models={}, state={}, autonomy={})):
            result = handle_system(dict(action='systemAudit'), self.root, None, False)
        self.assertTrue(result['pending_changes'])
        self.assertNotIn('ollama_context', json.loads((self.root/'settings.json').read_text()))
        with self.assertRaisesRegex(ValueError, 'local-only'):
            handle_system(dict(action='systemAudit'), self.root, None, True)

    def test_tune_action_live_applies_context(self):
        from dashboard_system import handle_system
        bot = unittest.mock.Mock()
        bot.cfg = {}
        hardware = dict(board='B', architecture='x86_64', cores=8, available_cores=8,
                        memory_mib={'MemTotal': 32768, 'MemAvailable': 30000},
                        hailo_hat={'present': False, 'arch': None, 'llm_capable': False, 'ollama_port': 11434},
                        low_power={'name': 'default', 'enabled': False, 'modest_host': False})
        with patch('hardware.report', return_value=hardware), \
                patch('grove_doctor.collect', return_value=dict(host={}, grove={}, models={}, state={}, autonomy={})):
            settings = json.loads((self.root/'settings.json').read_text())
            settings['ollama_context'] = 4096
            (self.root/'settings.json').write_text(json.dumps(settings, indent=2))
            result = handle_system(dict(action='systemTune'), self.root, bot, False)
        self.assertTrue(result['applied'])
        self.assertEqual(bot.cfg.get('ollama_context'), 8192)


if __name__ == '__main__':
    unittest.main()
