"""Install-time benchmark tests. No real runtime/server needed."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import model_benchmark


class BenchmarkRecord(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()

    def tearDown(self):
        self.folder.cleanup()

    def test_record_persists_and_lookup_is_per_host(self):
        entry = dict(tokens=32, seconds=2.0, tok_s=16.0, source='ollama',
                     host=model_benchmark.host_key(), at='2027-01-01T00:00:00+00:00')
        with patch.object(model_benchmark, 'benchmark', return_value=entry):
            saved = model_benchmark.record(self.folder.name, 'Coder', 'ollama:qwen3:8b')
        self.assertEqual(saved, entry)
        self.assertTrue((Path(self.folder.name) / 'grove-data' / 'model-benchmarks.json').is_file())
        self.assertEqual(model_benchmark.lookup(self.folder.name, 'Coder'), entry)
        self.assertIsNone(model_benchmark.lookup(self.folder.name, 'Coder', host='alien-2cpu-4g'))
        self.assertIsNone(model_benchmark.lookup(self.folder.name, 'Other'))
        self.assertEqual(model_benchmark.count(self.folder.name), 1)

    def test_record_swallows_runtime_failure(self):
        with patch.object(model_benchmark, 'benchmark', side_effect=ConnectionRefusedError('down')):
            self.assertIsNone(model_benchmark.record(self.folder.name, 'Coder', 'ollama:x'))
        self.assertEqual(model_benchmark.load(self.folder.name), {})

    def test_kill_switch_skips_benchmark(self):
        with patch.dict(os.environ, {'GROVE_MODEL_BENCHMARK': 'off'}), \
             patch.object(model_benchmark, 'benchmark') as run:
            self.assertIsNone(model_benchmark.record(self.folder.name, 'Coder', 'ollama:x'))
        run.assert_not_called()

    def test_corrupt_store_recovers_on_next_record(self):
        store = Path(self.folder.name) / 'grove-data' / 'model-benchmarks.json'
        store.parent.mkdir(parents=True)
        store.write_text('not json')
        entry = dict(tokens=32, seconds=1.0, tok_s=32.0, source='lamq',
                     host=model_benchmark.host_key(), at='2027-01-01T00:00:00+00:00')
        with patch.object(model_benchmark, 'benchmark', return_value=entry):
            model_benchmark.record(self.folder.name, 'Lamq', 'lamq:m')
        self.assertEqual(model_benchmark.lookup(self.folder.name, 'Lamq'), entry)


def _run(tokens, gen_seconds, prefill=(20, 0.5)):
    return dict(tokens=tokens, gen_seconds=gen_seconds, prefill=prefill, split=True, source='ollama')


class BenchmarkTransports(unittest.TestCase):
    def setUp(self):
        # Keep these tests off any real Ollama server: /api/ps is answered by a stub.
        patcher = patch.object(model_benchmark, '_ollama_resident', return_value=None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_ollama_location_reports_generation_and_prompt_rates_separately(self):
        runs = [_run(32, 2.0, prefill=(20, 0.5))] * 3
        with patch.object(model_benchmark, '_ollama', side_effect=runs):
            result = model_benchmark.benchmark('ollama:qwen3:8b')
        self.assertEqual(result['gen_tok_s'], 16.0)
        self.assertEqual(result['tok_s'], 16.0, 'the older field keeps the generation rate')
        self.assertEqual(result['prefill_tok_s'], 40.0)
        self.assertFalse(result['gen_includes_prefill'])
        self.assertEqual(result['source'], 'ollama')
        self.assertEqual(result['host'], model_benchmark.host_key())

    def test_each_metric_is_the_median_of_three_runs(self):
        runs = [_run(32, 2.0), _run(32, 4.0), _run(32, 2.5)]  # 16, 8, 12.8 tok/s
        with patch.object(model_benchmark, '_ollama', side_effect=runs) as measure:
            result = model_benchmark.benchmark('ollama:m')
        self.assertEqual(measure.call_count, 3)
        self.assertEqual(result['samples'], [16.0, 8.0, 12.8])
        self.assertEqual(result['gen_tok_s'], 12.8)
        self.assertEqual(result['runs'], 3)

    def test_one_slow_run_does_not_set_the_figure(self):
        runs = [_run(32, 2.0), _run(32, 2.0), _run(32, 40.0)]
        with patch.object(model_benchmark, '_ollama', side_effect=runs):
            result = model_benchmark.benchmark('ollama:m')
        self.assertEqual(result['gen_tok_s'], 16.0)

    def test_a_runtime_without_prompt_timing_has_no_prefill_figure(self):
        runs = [_run(32, 2.0, prefill=None)] * 3
        with patch.object(model_benchmark, '_ollama', side_effect=runs):
            result = model_benchmark.benchmark('ollama:m')
        self.assertIsNone(result['prefill_tok_s'])
        self.assertEqual(result['prefill_samples'], [])

    def test_lamq_location_is_labelled_as_including_prefill(self):
        lamq = dict(tokens=32, gen_seconds=4.0, prefill=None, split=False, source='lamq')
        with patch.object(model_benchmark, '_lamq', return_value=lamq):
            result = model_benchmark.benchmark('lamq:some-model', runs=1)
        self.assertEqual(result['tok_s'], 8.0)
        self.assertTrue(result['gen_includes_prefill'])
        self.assertIsNone(result['prefill_tok_s'])
        self.assertEqual(result['source'], 'lamq')

    def test_a_failed_run_fails_the_whole_benchmark(self):
        with patch.object(model_benchmark, '_ollama', side_effect=[_run(32, 2.0), ValueError('HTTP 500'), _run(32, 2.0)]):
            with self.assertRaises(ValueError):
                model_benchmark.benchmark('ollama:m')

    def test_ollama_parser_uses_the_runtime_timings_for_each_phase(self):
        reply = dict(eval_count=32, eval_duration=int(2e9), prompt_eval_count=20,
                     prompt_eval_duration=int(5e8), load_duration=int(9e9))

        class Response:
            status = 200

            def read(self, _limit):
                return json.dumps(reply).encode()

        class Connection:
            def __init__(self, *args, **kwargs):
                pass

            def request(self, *args, **kwargs):
                pass

            def getresponse(self):
                return Response()

            def close(self):
                pass

        with patch.object(model_benchmark, 'HTTPConnection', Connection):
            run = model_benchmark._ollama('m')
        self.assertEqual(run['tokens'], 32)
        self.assertEqual(run['gen_seconds'], 2.0, 'model load time is not counted')
        self.assertEqual(run['prefill'], (20, 0.5))

    def test_ollama_parser_falls_back_to_wall_time_without_a_timing(self):
        reply = dict(eval_count=10)

        class Response:
            status = 200

            def read(self, _limit):
                return json.dumps(reply).encode()

        class Connection:
            def __init__(self, *args, **kwargs):
                pass

            def request(self, *args, **kwargs):
                pass

            def getresponse(self):
                return Response()

            def close(self):
                pass

        with patch.object(model_benchmark, 'HTTPConnection', Connection):
            run = model_benchmark._ollama('m')
        self.assertGreaterEqual(run['gen_seconds'], 0)
        self.assertIsNone(run['prefill'])

    def test_unsupported_locations_raise(self):
        for location in ('models/x.gguf', 'cluster:worker/model', '', None):
            with self.assertRaises(ValueError):
                model_benchmark.benchmark(location)

    def test_host_key_shape(self):
        key = model_benchmark.host_key()
        self.assertIn('-', key)
        self.assertIn('cpu', key)


class InstallHook(unittest.TestCase):
    def test_pull_attaches_benchmark_when_runtime_answers(self):
        import chat_model_setup
        entry = dict(tokens=32, seconds=2.0, tok_s=16.0, source='ollama',
                     host='h', at='2027-01-01T00:00:00+00:00')
        with TemporaryDirectory() as folder:
            with patch.object(chat_model_setup, 'HTTPConnection', _FakePullConnection), \
                 patch('model_benchmark.record', return_value=entry) as record:
                result = chat_model_setup.pull('qwen25_coder_3b', folder)
            self.assertEqual(result['benchmark_tok_s'], 16.0)
            record.assert_called_once()

    def test_pull_still_succeeds_when_benchmark_fails(self):
        import chat_model_setup
        with TemporaryDirectory() as folder:
            with patch.object(chat_model_setup, 'HTTPConnection', _FakePullConnection), \
                 patch('model_benchmark.record', return_value=None):
                result = chat_model_setup.pull('qwen25_coder_3b', folder)
            self.assertNotIn('benchmark_tok_s', result)


class _FakePullResponse:
    def __init__(self):
        self.status = 200
        self._lines = [b'{"status": "success"}\n', b'']

    def readline(self, _size):
        return self._lines.pop(0) if self._lines else b''

    def read(self, _size=-1):
        return b'{}'


class _FakePullConnection:
    def __init__(self, *args, **kwargs):
        pass

    def request(self, *args, **kwargs):
        pass

    def getresponse(self):
        return _FakePullResponse()

    def close(self):
        pass


if __name__ == '__main__':
    unittest.main()


class _FakeMeminfo:
    """Stands in for model_benchmark._mem_read: total and available KiB, changeable mid-test."""

    def __init__(self, total_kib, available_kib):
        self.total = total_kib
        self.available = available_kib

    def __call__(self):
        return (self.total, self.available)


class ColdLoadAndMemory(unittest.TestCase):
    def test_only_the_first_run_unloads_the_model(self):
        runs = [_run(32, 2.0)] * 3
        with patch.object(model_benchmark, '_ollama', side_effect=runs) as measure, \
             patch.object(model_benchmark, '_ollama_resident', return_value=None):
            model_benchmark.benchmark('ollama:m')
        self.assertEqual([c.kwargs.get('cold') for c in measure.call_args_list], [True, False, False])

    def test_load_seconds_comes_from_the_cold_run(self):
        first = dict(_run(32, 2.0), load_seconds=6.5)
        runs = [first, _run(32, 2.0), _run(32, 2.0)]
        with patch.object(model_benchmark, '_ollama', side_effect=runs), \
             patch.object(model_benchmark, '_ollama_resident', return_value=None):
            result = model_benchmark.benchmark('ollama:m')
        self.assertEqual(result['load_seconds'], 6.5)

    def test_resident_size_is_reported_in_mib(self):
        with patch.object(model_benchmark, '_ollama', side_effect=[_run(32, 2.0)] * 3), \
             patch.object(model_benchmark, '_ollama_resident', return_value=2560 * 1048576):
            result = model_benchmark.benchmark('ollama:m')
        self.assertEqual(result['model_mib'], 2560)

    def test_lamq_has_no_load_or_resident_figure(self):
        lamq = dict(tokens=32, gen_seconds=4.0, prefill=None, split=False, source='lamq', load_seconds=None)
        with patch.object(model_benchmark, '_lamq', return_value=lamq):
            result = model_benchmark.benchmark('lamq:some-model', runs=1)
        self.assertIsNone(result['load_seconds'])
        self.assertIsNone(result['model_mib'])

    def test_a_failed_resident_lookup_does_not_fail_the_benchmark(self):
        with patch.object(model_benchmark, '_ollama', side_effect=[_run(32, 2.0)] * 3), \
             patch.object(model_benchmark, '_ollama_resident', side_effect=OSError('down')):
            result = model_benchmark.benchmark('ollama:m')
        self.assertIsNone(result['model_mib'])
        self.assertEqual(result['gen_tok_s'], 16.0)

    def test_unload_failure_is_best_effort(self):
        class Refused:
            def __init__(self, *args, **kwargs):
                pass

            def request(self, *args, **kwargs):
                raise ConnectionRefusedError('down')

            def close(self):
                pass

        with patch.object(model_benchmark, 'HTTPConnection', Refused):
            self.assertFalse(model_benchmark._ollama_unload('m'))

    def test_sampler_records_the_lowest_available_memory_seen(self):
        fake = _FakeMeminfo(8 * 1024 * 1024, 6 * 1024 * 1024)  # 8 GiB total, 6 GiB available
        with patch.object(model_benchmark, '_mem_read', fake):
            with model_benchmark._MemorySampler(interval=10) as sampler:
                fake.available = 1 * 1024 * 1024  # memory drops during the run
            summary = sampler.summary()
        self.assertEqual(summary['mem_total_mib'], 8192)
        self.assertEqual(summary['baseline_used_mib'], 2048)
        self.assertEqual(summary['peak_used_mib'], 7168)

    def test_sampler_is_empty_off_linux(self):
        with patch.object(model_benchmark, '_mem_read', return_value=None):
            with model_benchmark._MemorySampler() as sampler:
                pass
        self.assertEqual(sampler.summary(), dict(mem_total_mib=None, baseline_used_mib=None, peak_used_mib=None))

    def test_resident_parser_matches_the_requested_tag(self):
        reply = {'models': [{'name': 'other:1b', 'model': 'other:1b', 'size': 111},
                            {'name': 'qwen3:8b', 'model': 'qwen3:8b', 'size': 5 * 1048576}]}

        class Response:
            status = 200

            def read(self, _limit):
                return json.dumps(reply).encode()

        class Connection:
            def __init__(self, *args, **kwargs):
                pass

            def request(self, *args, **kwargs):
                pass

            def getresponse(self):
                return Response()

            def close(self):
                pass

        with patch.object(model_benchmark, 'HTTPConnection', Connection):
            self.assertEqual(model_benchmark._ollama_resident('qwen3:8b'), 5 * 1048576)
            self.assertIsNone(model_benchmark._ollama_resident('missing:1b'))
