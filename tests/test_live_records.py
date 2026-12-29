"""live_records: self-audit instruments over Grove's real record files.

settings_changes.log JSONL ({time, change, values}) drift/oscillation,
audit_trail hash-chain verification over real trail files, and
calibration computed from recorded predictions via self_model. All
read-only; paths must stay inside the workspace root; missing files
report exists=False instead of raising.
"""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import audit_trail
import live_records


class SettingsChangesTests(unittest.TestCase):
    LINES = [
        '{"time": 100, "change": "voice speed", "values": {"voice": {"speed": 100}}}',
        '{"time": 200, "change": "voice speed", "values": {"voice": {"speed": 120}}}',
        'not json at all',
        '{"time": 400, "change": "voice speed again", "values": {"voice": {"speed": 100}, "rate": 3}}',
    ]

    def test_inline_drift_and_oscillation(self):
        result = live_records.analyze(
            {'operation': 'settings_changes', 'lines': self.LINES})
        self.assertTrue(result['exists'])
        self.assertEqual(result['entries'], 3)
        self.assertEqual(result['malformed_lines'], 1)
        self.assertEqual(result['timespan_seconds'], 300)
        self.assertEqual(result['keys_changed'], 2)
        self.assertEqual(result['most_changed'][0], ['voice.speed', 3])
        self.assertEqual(result['oscillations'],
                         [{'key': 'voice.speed', 'flip_backs': 1}])
        self.assertEqual(result['distinct_change_summaries'], 2)

    def test_file_under_root(self):
        with TemporaryDirectory() as folder:
            Path(folder, 'settings_changes.log').write_text(
                '\n'.join(self.LINES) + '\n')
            result = live_records.analyze(
                {'operation': 'settings_changes', 'root': folder})
            self.assertTrue(result['exists'])
            self.assertEqual(result['entries'], 3)
            self.assertEqual(result['path'], 'settings_changes.log')

    def test_missing_file_reports_not_exists(self):
        with TemporaryDirectory() as folder:
            result = live_records.analyze(
                {'operation': 'settings_changes', 'root': folder})
            self.assertFalse(result['exists'])
            self.assertEqual(result['entries'], 0)
            self.assertEqual(result['most_changed'], [])

    def test_path_escape_rejected(self):
        with TemporaryDirectory() as folder:
            for bad in ('../outside.log', '/etc/passwd'):
                with self.subTest(bad=bad):
                    with self.assertRaises(ValueError):
                        live_records.analyze(
                            {'operation': 'settings_changes',
                             'path': bad, 'root': folder})

    def test_symlink_escape_rejected(self):
        with TemporaryDirectory() as folder:
            root = Path(folder) / 'root'
            root.mkdir()
            outside = Path(folder) / 'outside.log'
            outside.write_text('{}\n')
            (root / 'link.log').symlink_to(outside)
            with self.assertRaises(ValueError):
                live_records.analyze(
                    {'operation': 'settings_changes', 'path': 'link.log',
                     'root': str(root)})


class AuditChainTests(unittest.TestCase):
    def _trail(self, folder):
        path = Path(folder) / 'audit.jsonl'
        trail = audit_trail.AuditTrail(path)
        first = trail.append(dict(event='credential_set', credential='a'))
        trail.append(dict(event='credential_set', credential='b'))
        return path, first

    def test_chain_verifies_and_counts_events(self):
        with TemporaryDirectory() as folder:
            _path, first = self._trail(folder)
            result = live_records.analyze(
                {'operation': 'audit_chain', 'path': 'audit.jsonl',
                 'root': folder})
            self.assertTrue(result['chain_valid'])
            self.assertEqual(result['records'], 2)
            self.assertEqual(result['event_counts'], {'credential_set': 2})
            self.assertNotEqual(result['head_digest'], first['digest'])
            self.assertEqual(result['malformed_lines'], 0)

    def test_tampered_chain_detected(self):
        with TemporaryDirectory() as folder:
            path, _first = self._trail(folder)
            text = path.read_text()
            path.write_text(text.replace('"credential": "a"',
                                         '"credential": "z"', 1)
                            if '"credential": "a"' in text else
                            text.replace('"a"', '"z"', 1))
            result = live_records.analyze(
                {'operation': 'audit_chain', 'path': 'audit.jsonl',
                 'root': folder})
            self.assertFalse(result['chain_valid'])

    def test_malformed_line_invalidates(self):
        with TemporaryDirectory() as folder:
            path, _first = self._trail(folder)
            with path.open('a') as handle:
                handle.write('this is not json\n')
            result = live_records.analyze(
                {'operation': 'audit_chain', 'path': 'audit.jsonl',
                 'root': folder})
            self.assertFalse(result['chain_valid'])
            self.assertEqual(result['malformed_lines'], 1)

    def test_missing_file_and_inline_records(self):
        with TemporaryDirectory() as folder:
            missing = live_records.analyze(
                {'operation': 'audit_chain', 'path': 'nope.jsonl',
                 'root': folder})
            self.assertFalse(missing['exists'])
            self.assertIsNone(missing['chain_valid'])
        records = []
        prev = None
        for event in ('one', 'two'):
            payload = dict(event=event)
            prev = audit_trail.digest_for(prev, payload)
            records.append(dict(payload, prev=records[-1]['digest']
                                if records else None, digest=prev))
        result = live_records.analyze(
            {'operation': 'audit_chain', 'records': records})
        self.assertTrue(result['chain_valid'])
        self.assertEqual(result['event_counts'], {'one': 1, 'two': 1})


class CalibrationFileTests(unittest.TestCase):
    def test_inline_records_calibrate(self):
        result = live_records.analyze({
            'operation': 'calibration_file',
            'records': [{'confidence': 0.9, 'outcome': 1},
                        {'confidence': 0.1, 'outcome': 0}]})
        self.assertEqual(result['records_used'], 2)
        self.assertEqual(result['calibration']['n'], 2)
        self.assertAlmostEqual(result['calibration']['brier'], 0.01)
        self.assertAlmostEqual(
            result['calibration']['expected_calibration_error'], 0.1)

    def test_file_with_probability_keys_and_malformed(self):
        with TemporaryDirectory() as folder:
            Path(folder, 'preds.jsonl').write_text('\n'.join([
                '{"probability": 0.8, "outcome": 1}',
                '{"confidence": 0.2, "outcome": 0}',
                'garbage',
                '{"probability": 0.5}',
            ]) + '\n')
            result = live_records.analyze(
                {'operation': 'calibration_file', 'path': 'preds.jsonl',
                 'root': folder})
            self.assertEqual(result['records_used'], 2)
            self.assertEqual(result['malformed_lines'], 2)

    def test_missing_file_and_no_usable_records(self):
        with TemporaryDirectory() as folder:
            missing = live_records.analyze(
                {'operation': 'calibration_file', 'path': 'none.jsonl',
                 'root': folder})
            self.assertFalse(missing['exists'])
            self.assertIsNone(missing['calibration'])
            Path(folder, 'empty.jsonl').write_text('{"x": 1}\n')
            with self.assertRaises(ValueError):
                live_records.analyze(
                    {'operation': 'calibration_file', 'path': 'empty.jsonl',
                     'root': folder})

    def test_unknown_operation_rejected(self):
        with self.assertRaises(ValueError):
            live_records.analyze({'operation': 'nope'})


if __name__ == '__main__':
    unittest.main()
