"""Prometheus exposition: escaping, names, counters, omission of unknown readings.

    python -m unittest tests.test_metrics_export -v

The cross-check against prometheus_client runs only when that package is
installed. It is not a Grove dependency, so the test skips otherwise.
"""
import math
import os
import tempfile
import threading
import unittest
from pathlib import Path

import metrics_export
from metrics_export import Family, render, snapshot


class EscapingTest(unittest.TestCase):

    def test_label_values_escape_backslash_quote_and_newline(self):
        text = render([Family('grove_x', 'gauge', 'x', [({'path': 'a\\b"c\nd'}, 1)])])
        self.assertIn('grove_x{path="a\\\\b\\"c\\nd"} 1', text)

    def test_help_escapes_backslash_and_newline_but_not_quotes(self):
        text = render([Family('grove_x', 'gauge', 'line one\nline \\two "three"', [({}, 1)])])
        self.assertIn('# HELP grove_x line one\\nline \\\\two "three"', text)

    def test_unicode_label_values_pass_through(self):
        text = render([Family('grove_x', 'gauge', 'x', [({'name': 'Grove ✓'}, 1)])])
        self.assertIn('grove_x{name="Grove ✓"} 1', text)


class ValidationTest(unittest.TestCase):

    def test_counter_names_must_end_in_total(self):
        with self.assertRaisesRegex(ValueError, '_total'):
            render([Family('grove_asks', 'counter', 'x', [({}, 1)])])

    def test_bad_metric_names_are_refused(self):
        for bad in ('bad-name', '9starts_with_digit', '', 'has space'):
            with self.subTest(name=bad), self.assertRaises(ValueError):
                render([Family(bad, 'gauge', 'x', [({}, 1)])])

    def test_bad_label_names_are_refused(self):
        for bad in ('has-dash', '__reserved', '9x'):
            with self.subTest(label=bad), self.assertRaises(ValueError):
                render([Family('grove_x', 'gauge', 'x', [({bad: 'v'}, 1)])])

    def test_unknown_type_is_refused(self):
        with self.assertRaises(ValueError):
            render([Family('grove_x', 'histogram', 'x', [({}, 1)])])

    def test_every_family_needs_help_text(self):
        with self.assertRaises(ValueError):
            render([Family('grove_x', 'gauge', '', [({}, 1)])])

    def test_non_finite_and_non_numeric_values_are_refused(self):
        for bad in (float('nan'), float('inf'), float('-inf'), '5', None):
            with self.subTest(value=bad), self.assertRaises(ValueError):
                render([Family('grove_x', 'gauge', 'x', [({}, bad)])])

    def test_duplicate_families_are_refused(self):
        with self.assertRaises(ValueError):
            render([Family('grove_x', 'gauge', 'x', [({}, 1)]),
                    Family('grove_x', 'gauge', 'x', [({}, 2)])])

    def test_booleans_are_written_as_one_and_zero(self):
        text = render([Family('grove_x', 'gauge', 'x', [({}, True), ({'k': 'v'}, False)])])
        self.assertIn('grove_x 1\n', text)
        self.assertIn('grove_x{k="v"} 0\n', text)


class RenderTest(unittest.TestCase):

    def test_exact_output_for_a_small_family(self):
        text = render([Family('grove_x_total', 'counter', 'Things.', [({}, 3), ({'a': 'b'}, 4.5)])])
        self.assertEqual(text, '# HELP grove_x_total Things.\n'
                               '# TYPE grove_x_total counter\n'
                               'grove_x_total 3\n'
                               'grove_x_total{a="b"} 4.5\n')

    def test_labels_are_written_in_sorted_order(self):
        text = render([Family('grove_x', 'gauge', 'x', [({'z': '1', 'a': '2'}, 1)])])
        self.assertIn('grove_x{a="2",z="1"} 1', text)

    def test_empty_input_renders_nothing(self):
        self.assertEqual(render([]), '')

    def test_a_family_with_no_samples_is_left_out_entirely(self):
        text = render([Family('grove_x', 'gauge', 'x', []),
                       Family('grove_y', 'gauge', 'y', [({}, 2)])])
        self.assertNotIn('grove_x', text)
        self.assertEqual(text.count('# TYPE'), 1)


class SnapshotTest(unittest.TestCase):

    def test_unknown_readings_produce_no_samples_and_no_families(self):
        text = render(snapshot({}))
        self.assertNotIn('grove_temperature_celsius', text)
        self.assertNotIn('grove_memory_total_bytes', text)
        self.assertNotIn('grove_build_info', text)
        self.assertNotIn('grove_model_resident', text)
        # A counter the dashboard reports as 0 is still written, as 0.
        self.assertIn('grove_asks_total 0\n', render(snapshot({'asks_total': 0})))

    def test_a_missing_temperature_sensor_is_absent_not_zero(self):
        text = render(snapshot({'temperature_c': None}))
        self.assertNotIn('grove_temperature_celsius', text)

    def test_memory_is_exported_in_bytes(self):
        text = render(snapshot({'memory_total_mib': 4096, 'memory_available_mib': 1024}))
        self.assertIn('grove_memory_total_bytes 4294967296\n', text)
        self.assertIn('grove_memory_available_bytes 1073741824\n', text)

    def test_process_memory_has_one_sample_per_process(self):
        text = render(snapshot({'server_rss_mib': 100.0, 'worker_rss_mib': None}))
        self.assertIn('grove_process_resident_memory_bytes{process="dashboard"} 104857600\n', text)
        self.assertNotIn('model_worker', text)

    def test_model_residency_is_zero_or_one(self):
        self.assertIn('grove_model_resident 0\n', render(snapshot({'model_resident': False})))
        self.assertIn('grove_model_resident 1\n', render(snapshot({'model_resident': True})))

    def test_build_info_carries_the_version_label(self):
        text = render(snapshot({'version': '1.10.0'}))
        self.assertIn('grove_build_info{version="1.10.0"} 1\n', text)

    def test_full_readings_render_every_family_with_help_and_type(self):
        readings = dict(version='1.10.0', memory_total_mib=4096, memory_available_mib=2048,
                        load_1m=0.5, temperature_c=51.2, model_resident=True,
                        server_rss_mib=120.0, worker_rss_mib=800.0, asks_total=7,
                        ask_seconds_total=12.5, cluster_workers_configured=2)
        text = render(snapshot(readings))
        families = [line.split()[2] for line in text.splitlines() if line.startswith('# TYPE')]
        self.assertEqual(len(families), 10)
        for name in families:
            self.assertIn('# HELP ' + name + ' ', text)
        self.assertIn('grove_temperature_celsius 51.2\n', text)
        self.assertIn('grove_cluster_workers_configured 2\n', text)

    def test_counters_are_typed_as_counters(self):
        text = render(snapshot({'asks_total': 1, 'ask_seconds_total': 0.5}))
        self.assertIn('# TYPE grove_asks_total counter', text)
        self.assertIn('# TYPE grove_ask_duration_seconds_total counter', text)


class AskCounterTest(unittest.TestCase):

    def test_records_count_and_total_time(self):
        counter = metrics_export.AskCounter()
        counter.record(0.25)
        counter.record(0.75)
        self.assertEqual(counter.snapshot(), (2, 1.0))

    def test_negative_or_non_finite_durations_are_refused(self):
        counter = metrics_export.AskCounter()
        for bad in (-1.0, float('nan'), float('inf')):
            with self.subTest(value=bad), self.assertRaises(ValueError):
                counter.record(bad)
        self.assertEqual(counter.snapshot(), (0, 0.0))

    def test_counts_are_exact_across_threads(self):
        counter = metrics_export.AskCounter()

        def work():
            for _ in range(1000):
                counter.record(0.001)

        threads = [threading.Thread(target=work) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        count, seconds = counter.snapshot()
        self.assertEqual(count, 8000)
        self.assertTrue(math.isclose(seconds, 8.0, rel_tol=1e-9))


class TemperatureTest(unittest.TestCase):

    def test_millidegrees_become_celsius_rounded_to_a_tenth(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'temp'
            path.write_text('51234\n')
            self.assertEqual(metrics_export.read_temperature(path), 51.2)

    def test_missing_garbage_and_non_finite_sensors_give_none(self):
        with tempfile.TemporaryDirectory() as folder:
            missing = Path(folder) / 'missing'
            self.assertIsNone(metrics_export.read_temperature(missing))
            for text in ('not a number\n', 'nan\n', 'inf\n'):
                path = Path(folder) / 'temp'
                path.write_text(text)
                with self.subTest(text=text):
                    self.assertIsNone(metrics_export.read_temperature(path))


@unittest.skipUnless(os.environ.get('GROVE_CROSSCHECK_PROMETHEUS') == '1',
                     'set GROVE_CROSSCHECK_PROMETHEUS=1 with prometheus_client installed')
class ReferenceParserTest(unittest.TestCase):
    """The text must parse with the reference client. Run on demand only."""

    def test_output_parses_with_prometheus_client(self):
        from prometheus_client.parser import text_string_to_metric_families
        readings = dict(version='1.10.0', memory_total_mib=4096, memory_available_mib=2048,
                        load_1m=0.5, temperature_c=51.2, model_resident=True,
                        server_rss_mib=120.0, worker_rss_mib=800.0, asks_total=7,
                        ask_seconds_total=12.5, cluster_workers_configured=2)
        families = {f.name: f for f in text_string_to_metric_families(
            render(snapshot(readings)))}
        self.assertEqual(families['grove_asks'].type, 'counter')
        self.assertEqual(families['grove_memory_total_bytes'].samples[0].value, 4294967296)


if __name__ == '__main__':
    unittest.main()
