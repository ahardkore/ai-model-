"""GGUF header reader, its bounds, the memory estimate, and the tight-tier gate.

Fixtures are GGUF files written by the test itself, so nothing needs a real
model. The official ``gguf`` package is used for a cross-check when it is
installed, and skipped otherwise. One real adapter from the repository checks
a file the estimate must refuse.

    python -m unittest tests.test_gguf_header -v
"""
import math
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import gguf_header
import low_power
from gguf_header import GGUFHeaderError

ROOT = Path(__file__).resolve().parent.parent
MIB = 1024 * 1024


def text(value):
    data = value.encode('utf-8')
    return struct.pack('<Q', len(data)) + data


def u32_kv(key, value):
    return text(key) + struct.pack('<I', 4) + struct.pack('<I', value)


def string_kv(key, value):
    return text(key) + struct.pack('<I', 8) + text(value)


def array_kv(key, element_type, count, payload):
    return (text(key) + struct.pack('<I', 9) + struct.pack('<I', element_type)
            + struct.pack('<Q', count) + payload)


def tokens_kv(words):
    payload = b''.join(text(word) for word in words)
    return array_kv('tokenizer.ggml.tokens', 8, len(words), payload)


def gguf_bytes(entries, version=3, tensor_count=0, kv_count=None):
    count = len(entries) if kv_count is None else kv_count
    header = b'GGUF' + struct.pack('<I', version) + struct.pack('<Q', tensor_count)
    return header + struct.pack('<Q', count) + b''.join(entries)


def llama_dimensions(layers=2, head=4, head_kv=2, embedding=64, key=16, value=16):
    return [
        u32_kv('llama.block_count', layers),
        u32_kv('llama.embedding_length', embedding),
        u32_kv('llama.attention.head_count', head),
        u32_kv('llama.attention.head_count_kv', head_kv),
        u32_kv('llama.attention.key_length', key),
        u32_kv('llama.attention.value_length', value),
    ]


def llama_model(vocab=3, layers=2, head=4, head_kv=2, embedding=64, key=16, value=16):
    """Architecture and dimensions, then the vocabulary, as llama.cpp writes them."""
    words = ['w%d' % i for i in range(vocab)]
    return [string_kv('general.architecture', 'llama')] + llama_dimensions(
        layers, head, head_kv, embedding, key, value) + [tokens_kv(words)]


class FileCase(unittest.TestCase):
    """Writes GGUF bytes into a temporary folder."""

    def setUp(self):
        self._folder = tempfile.TemporaryDirectory()
        self.folder = Path(self._folder.name)

    def tearDown(self):
        self._folder.cleanup()

    def write(self, data, name='model.gguf', pad_to=None):
        if pad_to is not None and len(data) < pad_to:
            data = data + b'\0' * (pad_to - len(data))
        path = self.folder / name
        path.write_bytes(data)
        return path


class ReadHeaderTest(FileCase):

    def test_reads_dimensions_and_vocabulary(self):
        path = self.write(gguf_bytes(llama_model(vocab=3)))
        info = gguf_header.read_header(path)
        self.assertEqual(info['version'], 3)
        self.assertEqual(info['architecture'], 'llama')
        self.assertEqual(info['n_vocab'], 3)
        self.assertEqual(info['values'], {
            'block_count': 2, 'embedding_length': 64, 'attention.head_count': 4,
            'attention.head_count_kv': 2, 'attention.key_length': 16,
            'attention.value_length': 16})
        self.assertEqual(info['size'], path.stat().st_size)

    def test_per_layer_head_counts_take_the_largest_value(self):
        entries = [string_kv('general.architecture', 'llama'),
                   u32_kv('llama.block_count', 3), u32_kv('llama.embedding_length', 96),
                   array_kv('llama.attention.head_count', 4, 3,
                            struct.pack('<3I', 4, 8, 4)),
                   array_kv('llama.attention.head_count_kv', 4, 3,
                            struct.pack('<3I', 2, 2, 2)),
                   tokens_kv(['a'])]
        info = gguf_header.read_header(self.write(gguf_bytes(entries)))
        self.assertEqual(info['values']['attention.head_count'], 8)
        self.assertEqual(info['values']['attention.head_count_kv'], 2)

    def test_values_of_other_types_are_skipped_correctly(self):
        entries = [
            string_kv('general.architecture', 'llama'),
            text('general.name') + struct.pack('<I', 8) + text('a name with bytes'),
            text('general.flag') + struct.pack('<I', 7) + b'\x01',
            text('general.rate') + struct.pack('<I', 6) + struct.pack('<f', 1.5),
            text('general.ratio') + struct.pack('<I', 12) + struct.pack('<d', 2.5),
            text('general.small') + struct.pack('<I', 0) + b'\x07',
            text('general.big') + struct.pack('<I', 11) + struct.pack('<q', -9),
            array_kv('general.numbers', 5, 2, struct.pack('<2i', 1, -2)),
            array_kv('general.words', 8, 2, text('x') + text('yz')),
        ] + llama_dimensions() + [tokens_kv(['a', 'b'])]
        info = gguf_header.read_header(self.write(gguf_bytes(entries)))
        self.assertEqual(info['values']['block_count'], 2)
        self.assertEqual(info['n_vocab'], 2)

    def test_stops_before_a_tokens_array_it_does_not_need(self):
        # The vocabulary count is enough for the estimate. The strings after
        # it are never read, so a file that ends right after the count is fine.
        header_only = (gguf_bytes(llama_model(vocab=1)[:-1] + [
            text('tokenizer.ggml.tokens') + struct.pack('<I', 9)
            + struct.pack('<I', 8) + struct.pack('<Q', 200000)],
            kv_count=len(llama_model(vocab=1))))
        info = gguf_header.read_header(self.write(header_only))
        self.assertEqual(info['n_vocab'], 200000)

    def test_tokens_before_the_dimensions_still_work(self):
        entries = [string_kv('general.architecture', 'llama'), tokens_kv(['a', 'b', 'c'])]
        entries += llama_dimensions()
        info = gguf_header.read_header(self.write(gguf_bytes(entries)))
        self.assertEqual(info['n_vocab'], 3)
        self.assertEqual(info['values']['block_count'], 2)

    def test_a_value_of_another_architecture_is_not_used(self):
        entries = [string_kv('general.architecture', 'llama'),
                   u32_kv('qwen3.block_count', 99)] + llama_model(vocab=1)[1:]
        info = gguf_header.read_header(self.write(gguf_bytes(entries)))
        self.assertEqual(info['values']['block_count'], 2)


class ReadHeaderRefusalTest(FileCase):

    def assertRefused(self, data, fragment=None, name='model.gguf'):
        with self.assertRaises(GGUFHeaderError) as raised:
            gguf_header.read_header(self.write(data, name=name))
        if fragment:
            self.assertIn(fragment, str(raised.exception))

    def test_not_a_gguf_file(self):
        self.assertRefused(b'x' * 100, 'not a GGUF file')

    def test_version_one_is_refused_not_guessed(self):
        self.assertRefused(gguf_bytes(llama_model(), version=1), 'not supported')

    def test_unknown_version_is_refused(self):
        self.assertRefused(gguf_bytes(llama_model(), version=4), 'not supported')

    def test_a_truncated_header_is_refused(self):
        data = gguf_bytes(llama_model())
        self.assertRefused(data[:30], 'runs past the end')

    def test_too_many_metadata_entries_is_refused_before_reading_them(self):
        data = gguf_bytes([], kv_count=70000)
        self.assertRefused(data, 'metadata entries exceed')

    def test_a_key_longer_than_the_limit_is_refused(self):
        key = 'k' * (gguf_header.MAX_KEY_BYTES + 1)
        self.assertRefused(gguf_bytes([u32_kv(key, 1)]), 'exceeds the')

    def test_a_key_that_is_not_utf8_is_refused(self):
        bad = struct.pack('<Q', 2) + b'\xff\xfe' + struct.pack('<I', 4) + struct.pack('<I', 1)
        self.assertRefused(gguf_bytes([bad]), 'not UTF-8')

    def test_a_string_claiming_more_bytes_than_the_file_is_refused(self):
        claim = text('general.name') + struct.pack('<I', 8) + struct.pack('<Q', 2 ** 60)
        self.assertRefused(gguf_bytes([claim]), 'runs past the end')

    def test_a_skipped_string_claiming_too_much_is_refused(self):
        claim = text('general.name') + struct.pack('<I', 8) + struct.pack('<Q', 2 ** 40)
        self.assertRefused(gguf_bytes([claim]))

    def test_an_array_count_larger_than_the_file_is_refused(self):
        entry = array_kv('general.numbers', 4, 2 ** 40, b'\0' * 8)
        self.assertRefused(gguf_bytes([entry]), 'exceeds the')

    def test_a_string_array_claiming_more_elements_than_bytes_is_refused(self):
        entry = array_kv('general.words', 8, 10_000, text('a'))
        self.assertRefused(gguf_bytes([entry]), 'more elements than the file holds')

    def test_nested_arrays_are_refused(self):
        entry = array_kv('general.nested', 9, 1, b'\0' * 12)
        self.assertRefused(gguf_bytes([entry]), 'nested arrays')

    def test_an_unknown_value_type_is_refused(self):
        entry = text('general.mystery') + struct.pack('<I', 99) + b'\0' * 8
        self.assertRefused(gguf_bytes([entry]), 'unknown metadata value type')

    def test_a_vocabulary_count_that_is_implausible_is_refused(self):
        entry = array_kv('tokenizer.ggml.tokens', 8, gguf_header.MAX_DIMENSION + 1, b'')
        self.assertRefused(gguf_bytes([entry]), 'implausible')

    def test_a_per_layer_array_over_the_limit_is_refused(self):
        count = gguf_header.MAX_LAYER_ARRAY + 1
        entry = array_kv('llama.attention.head_count', 4, count, b'\0' * 4 * count)
        self.assertRefused(gguf_bytes([entry]), 'per-layer array')

    def test_a_per_layer_array_of_strings_is_refused(self):
        entry = array_kv('llama.attention.head_count', 8, 1, text('4'))
        self.assertRefused(gguf_bytes([entry]), 'non-integer')

    def test_an_empty_file_is_refused(self):
        self.assertRefused(b'', 'not a GGUF file')


class EstimateTest(unittest.TestCase):

    def info(self, **overrides):
        base = dict(architecture='llama', size=1000,
                    n_vocab=1000,
                    values={'block_count': 2, 'embedding_length': 64,
                            'attention.head_count': 4, 'attention.head_count_kv': 2,
                            'attention.key_length': 16, 'attention.value_length': 16})
        base.update(overrides)
        return base

    def test_f16_arithmetic_is_exact(self):
        result = gguf_header.estimate(self.info(), n_ctx=1024)
        kv = 1024 * 2 * 2 * (16 + 16) * 2
        logits = min(1024, gguf_header.LOGITS_BATCH) * 1000 * 4
        self.assertEqual(result['kv_cache_bytes'], kv)
        self.assertEqual(result['logits_bytes'], logits)
        self.assertEqual(result['total_bytes'],
                         1000 + kv + logits + gguf_header.RUNTIME_BYTES)
        self.assertEqual(result['cache_type'], 'f16')

    def test_q8_cache_uses_34_bytes_per_32_elements(self):
        result = gguf_header.estimate(self.info(), n_ctx=1024, cache_type='q8_0')
        elements = 1024 * 2 * 2 * 32
        self.assertEqual(result['kv_cache_bytes'], math.ceil(elements * 34 / 32))

    def test_q4_cache_is_smaller_than_q8(self):
        q8 = gguf_header.estimate(self.info(), n_ctx=2048, cache_type='q8_0')
        q4 = gguf_header.estimate(self.info(), n_ctx=2048, cache_type='q4_0')
        self.assertLess(q4['kv_cache_bytes'], q8['kv_cache_bytes'])

    def test_the_logits_buffer_stops_growing_past_the_batch(self):
        a = gguf_header.estimate(self.info(), n_ctx=1024)['logits_bytes']
        b = gguf_header.estimate(self.info(), n_ctx=8192)['logits_bytes']
        self.assertEqual(a, b)

    def test_the_kv_cache_grows_with_the_context(self):
        a = gguf_header.estimate(self.info(), n_ctx=1024)['kv_cache_bytes']
        b = gguf_header.estimate(self.info(), n_ctx=4096)['kv_cache_bytes']
        self.assertEqual(b, 4 * a)

    def test_key_and_value_lengths_default_from_the_embedding(self):
        values = {'block_count': 2, 'embedding_length': 64, 'attention.head_count': 4}
        result = gguf_header.estimate(self.info(values=values), n_ctx=64)
        self.assertEqual(result['key_length'], 16)
        self.assertEqual(result['value_length'], 16)
        self.assertEqual(result['kv_heads'], 4, 'KV heads default to the head count')

    def test_missing_block_count_is_refused(self):
        values = {'embedding_length': 64, 'attention.head_count': 4}
        with self.assertRaises(GGUFHeaderError):
            gguf_header.estimate(self.info(values=values))

    def test_missing_vocabulary_is_refused(self):
        with self.assertRaises(GGUFHeaderError):
            gguf_header.estimate(self.info(n_vocab=None))

    def test_a_dimension_that_is_not_plausible_is_refused(self):
        values = {'block_count': 0, 'embedding_length': 64, 'attention.head_count': 4}
        with self.assertRaises(GGUFHeaderError):
            gguf_header.estimate(self.info(values=values))

    def test_unknown_cache_type_is_refused(self):
        with self.assertRaises(ValueError):
            gguf_header.estimate(self.info(), cache_type='q2_k')

    def test_context_must_be_a_positive_integer(self):
        for bad in (0, -1, 1.5, True, gguf_header.MAX_CONTEXT + 1):
            with self.assertRaises(ValueError, msg=repr(bad)):
                gguf_header.estimate(self.info(), n_ctx=bad)


class RealFileTest(unittest.TestCase):
    """The repository's LoRA adapter has no dimensions, so it must be refused cleanly."""

    PATH = ROOT / 'releases' / 'v0.99-lora' / 'adapter99.gguf'

    @unittest.skipUnless(PATH.is_file(), 'adapter fixture not present')
    def test_adapter_header_reads_and_cannot_be_estimated(self):
        info = gguf_header.read_header(self.PATH)
        self.assertEqual(info['version'], 3)
        self.assertEqual(info['architecture'], 'qwen3')
        self.assertEqual(info['tensor_count'], 2)
        self.assertEqual(info['kv_count'], 4)
        self.assertIsNone(info['n_vocab'])
        with self.assertRaises(GGUFHeaderError):
            gguf_header.estimate(info)


class OfficialWriterCrossCheckTest(FileCase):
    """Cross-checks the reader against the official ``gguf`` package when installed."""

    def setUp(self):
        super().setUp()
        try:
            import gguf
            import numpy
        except ImportError:
            self.skipTest('gguf or numpy is not installed')
        self.gguf = gguf
        self.numpy = numpy

    def test_fields_match_what_the_official_writer_wrote(self):
        path = self.folder / 'official.gguf'
        writer = self.gguf.GGUFWriter(str(path), 'llama')
        writer.add_block_count(2)
        writer.add_context_length(4096)
        writer.add_embedding_length(64)
        writer.add_head_count(4)
        writer.add_head_count_kv(2)
        writer.add_key_length(16)
        writer.add_value_length(16)
        writer.add_tokenizer_model('llama')
        writer.add_token_list(['a', 'bb', 'ccc', 'dddd', 'e'])
        writer.add_token_scores([0.0] * 5)
        writer.add_token_types([1] * 5)
        writer.add_tensor('blk.0.w', self.numpy.zeros((4, 4), dtype=self.numpy.float32))
        writer.write_header_to_file()
        writer.write_kv_data_to_file()
        writer.write_tensors_to_file()
        writer.close()

        info = gguf_header.read_header(path)
        self.assertEqual(info['architecture'], 'llama')
        self.assertEqual(info['n_vocab'], 5)
        self.assertEqual(info['values']['block_count'], 2)
        self.assertEqual(info['values']['attention.head_count_kv'], 2)
        self.assertEqual(info['values']['attention.key_length'], 16)
        self.assertEqual(info['size'], path.stat().st_size)


class GateTest(FileCase):
    """The tight-tier refusal, with the estimate where it matters."""

    def setUp(self):
        super().setUp()
        self.tight = {'GROVE_PROFILE': 'pi5-4gb'}

    def gate(self, path, available_mib, profile=None, **kwargs):
        env = {'GROVE_PROFILE': profile} if profile else self.tight
        with patch.dict(os.environ, env), \
                patch.object(low_power, 'host_memory_mib',
                             return_value={'MemAvailable': available_mib}):
            return low_power.gguf_memory_error(path, **kwargs)

    def test_a_small_file_with_a_huge_vocabulary_is_refused_by_the_estimate(self):
        # The file is tiny, so the old size rule would pass it. The logits
        # buffer for a 200,000-token vocabulary is what breaks the budget.
        path = self.write(gguf_bytes(llama_model(vocab=1)[:-1] + [
            text('tokenizer.ggml.tokens') + struct.pack('<I', 9)
            + struct.pack('<I', 8) + struct.pack('<Q', 200000)],
            kv_count=len(llama_model(vocab=1))))
        message = self.gate(path, available_mib=500)
        self.assertIsNotNone(message)
        self.assertIn('estimate', message)
        self.assertIn('logits buffer', message)
        self.assertIn('three quarters of free RAM', message)

    def test_the_same_file_fits_with_enough_memory(self):
        path = self.write(gguf_bytes(llama_model(vocab=1)[:-1] + [
            text('tokenizer.ggml.tokens') + struct.pack('<I', 9)
            + struct.pack('<I', 8) + struct.pack('<Q', 200000)],
            kv_count=len(llama_model(vocab=1))))
        self.assertIsNone(self.gate(path, available_mib=4000))

    def test_the_context_length_changes_the_decision(self):
        # A model with a large KV cache per token: fine at 1,024 tokens,
        # refused at 100,000.
        entries = [string_kv('general.architecture', 'llama')] + llama_dimensions(
            layers=32, head=8, head_kv=8, embedding=1024, key=128, value=128) + [tokens_kv(['a'])]
        path = self.write(gguf_bytes(entries), pad_to=10 * MIB)
        self.assertIsNone(self.gate(path, available_mib=2000, n_ctx=1024))
        self.assertIsNotNone(self.gate(path, available_mib=2000, n_ctx=100_000))

    def test_the_cache_type_changes_the_decision(self):
        entries = [string_kv('general.architecture', 'llama')] + llama_dimensions(
            layers=32, head=8, head_kv=8, embedding=1024, key=128, value=128) + [tokens_kv(['a'])]
        path = self.write(gguf_bytes(entries), pad_to=10 * MIB)
        info = gguf_header.read_header(path)
        f16 = gguf_header.estimate(info, n_ctx=8192, cache_type='f16')['total_bytes']
        q8 = gguf_header.estimate(info, n_ctx=8192, cache_type='q8_0')['total_bytes']
        self.assertLess(q8, f16)
        # A budget between the two: f16 is refused, q8_0 fits.
        available = math.ceil((f16 + q8) / 2 / MIB / 0.75) + 1
        self.assertIsNotNone(self.gate(path, available_mib=available, n_ctx=8192, cache_type=None))
        self.assertIsNone(self.gate(path, available_mib=available, n_ctx=8192, cache_type='q8_0'))

    def test_a_file_that_is_not_gguf_falls_back_to_the_size_rule(self):
        path = self.write(b'x' * (100 * MIB), name='model.gguf')
        message = self.gate(path, available_mib=100)
        self.assertIsNotNone(message)
        self.assertIn('is 100 MiB', message)
        self.assertNotIn('estimate', message)
        self.assertIsNone(self.gate(path, available_mib=100000))

    def test_a_gguf_without_the_needed_fields_falls_back_to_the_size_rule(self):
        path = self.write(gguf_bytes([string_kv('general.architecture', 'llama')]),
                          pad_to=50 * MIB)
        self.assertIsNotNone(self.gate(path, available_mib=10))
        self.assertIsNone(self.gate(path, available_mib=100000))

    def test_the_laptop_tier_never_refuses(self):
        path = self.write(b'x' * (100 * MIB))
        self.assertIsNone(self.gate(path, available_mib=1, profile='laptop'))

    def test_an_unknown_cache_type_falls_back_to_the_size_rule(self):
        # gguf_worker only passes valid names, so an unknown one is a caller
        # bug. The gate then uses the size rule rather than crashing.
        path = self.write(gguf_bytes(llama_model()), pad_to=1 * MIB)
        self.assertIsNone(self.gate(path, available_mib=100000, cache_type='bogus'))


if __name__ == '__main__':
    unittest.main()
