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


class BenchmarkTransports(unittest.TestCase):
    def test_ollama_location_delegates_and_computes_rate(self):
        with patch.object(model_benchmark, '_ollama', return_value=(32, 2.0, 'ollama')):
            result = model_benchmark.benchmark('ollama:qwen3:8b')
        self.assertEqual(result['tok_s'], 16.0)
        self.assertEqual(result['source'], 'ollama')
        self.assertEqual(result['host'], model_benchmark.host_key())

    def test_lamq_location_delegates(self):
        with patch.object(model_benchmark, '_lamq', return_value=(32, 4.0, 'lamq')):
            result = model_benchmark.benchmark('lamq:some-model')
        self.assertEqual(result['tok_s'], 8.0)
        self.assertEqual(result['source'], 'lamq')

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
