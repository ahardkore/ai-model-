"""Speculative decoding for the GGUF worker. Logic tests run anywhere.

The engine tests need llama-cpp-python and the ``gguf`` writer; they skip
when either is missing (the project venv has neither). They build a tiny
random-weight model, so they check plumbing and exact output match, not speed.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import grove_speculation as gs  # noqa: E402


class Plan(unittest.TestCase):
    def test_off_is_the_default(self):
        self.assertEqual(gs.plan('missing.gguf', 1024, {})['mode'], 'off')

    def test_an_unknown_mode_turns_speculation_off_with_a_reason(self):
        result = gs.plan('missing.gguf', 1024, {'GROVE_GGUF_SPECULATIVE': 'turbo'})
        self.assertEqual(result['mode'], 'off')
        self.assertIn('unknown mode', result['reason'])

    def test_an_unreadable_model_turns_speculation_off(self):
        result = gs.plan('missing.gguf', 1024, {'GROVE_GGUF_SPECULATIVE': 'lookup'})
        self.assertEqual(result['mode'], 'off')
        self.assertIn('unreadable', result['reason'])

    def test_large_vocabulary_is_refused_with_the_numbers(self):
        with patch.dict('sys.modules', {'gguf_header': _header(262144)}):
            result = gs.plan('m.gguf', 1024, {'GROVE_GGUF_SPECULATIVE': 'lookup'})
        self.assertEqual(result['mode'], 'off')
        self.assertIn('1024 MiB', result['reason'])

    def test_lookup_costs_the_full_logits_buffer(self):
        with patch.dict('sys.modules', {'gguf_header': _header(49152)}):
            result = gs.plan('m.gguf', 1024, {'GROVE_GGUF_SPECULATIVE': 'lookup'})
        self.assertEqual(result['mode'], 'lookup')
        self.assertEqual(result['extra_mib'], 192)  # 1024 * 49152 * 4 bytes
        self.assertEqual(result['tokens'], gs.DEFAULT_TOKENS)

    def test_a_missing_draft_falls_back_to_lookup(self):
        with patch.dict('sys.modules', {'gguf_header': _header(49152)}):
            result = gs.plan('m.gguf', 1024, {'GROVE_GGUF_SPECULATIVE': 'draft',
                                              'GROVE_GGUF_DRAFT_MODEL': '/nope/small.gguf'})
        self.assertEqual(result['mode'], 'lookup')
        self.assertIsNone(result['draft'])
        self.assertIn('not found', result['reason'])

    def test_a_draft_is_counted_in_the_memory_cap(self):
        with tempfile.TemporaryDirectory() as folder:
            draft = Path(folder) / 'small.gguf'
            draft.write_bytes(b'x' * (3 * 1024 * 1024))
            with patch.dict('sys.modules', {'gguf_header': _header(49152)}):
                result = gs.plan('m.gguf', 1024, {'GROVE_GGUF_SPECULATIVE': 'draft',
                                                  'GROVE_GGUF_DRAFT_MODEL': str(draft)})
        self.assertEqual(result['mode'], 'draft')
        self.assertEqual(result['draft'], str(draft))
        self.assertGreater(result['extra_mib'], 192 + 3 + gs.DRAFT_OVERHEAD_MIB)

    def test_token_count_is_bounded(self):
        with patch.dict('sys.modules', {'gguf_header': _header(49152)}):
            self.assertEqual(gs.plan('m.gguf', 1024, {'GROVE_GGUF_SPECULATIVE': 'lookup',
                                                     'GROVE_GGUF_SPECULATIVE_TOKENS': '99'})['tokens'],
                             gs.DEFAULT_TOKENS)
            self.assertEqual(gs.plan('m.gguf', 1024, {'GROVE_GGUF_SPECULATIVE': 'lookup',
                                                     'GROVE_GGUF_SPECULATIVE_TOKENS': '8'})['tokens'], 8)


def _header(n_vocab):
    import types
    module = types.ModuleType('gguf_header')
    module.read_header = lambda path: {'n_vocab': n_vocab}
    return module


class Score(unittest.TestCase):
    def test_a_fully_matching_proposal_is_accepted(self):
        emitted = [5, 6, 7, 8, 9]
        # prompt length 2, so the first proposal is checked against emitted[0] onward
        self.assertEqual(gs.score([(2, [5, 6, 7])], 2, emitted), (3, 3))

    def test_the_first_mismatch_ends_the_proposal(self):
        self.assertEqual(gs.score([(2, [5, 9, 7])], 2, [5, 6, 7]), (1, 2))

    def test_positions_the_generation_never_reached_are_not_compared(self):
        self.assertEqual(gs.score([(2, [5, 6, 7, 8])], 2, [5, 6]), (2, 2))

    def test_a_later_call_uses_its_own_context_length(self):
        records = [(2, [5, 6]), (6, [9, 9])]
        # the second call's context is 6 tokens: 2 prompt + 4 emitted, so its proposals line up at index 4
        self.assertEqual(gs.score(records, 2, [5, 6, 7, 8, 9, 9]), (4, 4))
        self.assertEqual(gs.score(records, 2, [5, 6, 7, 8]), (2, 2))


class FakeEngine:
    """Stands in for llama_cpp.Llama.generate: yields a fixed script."""

    def __init__(self, script):
        self.script = list(script)
        self.eos = -1

    def generate(self, tokens, *args, **kwargs):
        for token in self.script:
            yield token

    def token_eos(self):
        return self.eos


class Speculation(unittest.TestCase):
    def test_totals_and_log_follow_each_request(self):
        engine = FakeEngine([5, 6, 7])
        draft = gs.Recorder(lambda input_ids, **kwargs: [5, 6])
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / 'speculation.jsonl'
            spec = gs.Speculation(engine, draft, 'lookup', 'm.gguf', None, log_path=log)
            spec.begin()
            list(engine.generate([1, 2]))
            engine.script = [5, 6, 7]
            # the draft is called with the context; emulate one call at prompt length 2 with 0 emitted
            draft.records.append((2, [5, 6]))
            line = spec.finish()
            lines = log.read_text().splitlines()
        self.assertEqual(line['emitted'], 3)
        self.assertEqual(line['accepted'], 2)
        self.assertEqual(json.loads(lines[-1])['rate'], 1.0)
        self.assertEqual(spec.totals['requests'], 1)

    def test_off_mode_leaves_the_engine_alone(self):
        engine = FakeEngine([1])
        gs.Speculation(engine, None, 'off', 'm.gguf', None)
        self.assertNotIn('generate', vars(engine))

    def test_the_log_stops_growing_past_its_limit(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / 'speculation.jsonl'
            log.write_text('x' * (gs.LOG_LIMIT + 1))
            spec = gs.Speculation(FakeEngine([]), None, 'lookup', 'm.gguf', None, log_path=log)
            spec._log({'a': 1})
            self.assertEqual(log.stat().st_size, gs.LOG_LIMIT + 1)


def _tiny_models(folder):
    try:
        import gguf  # noqa: F401
        from llama_cpp import Llama  # noqa: F401
    except ImportError:
        raise unittest.SkipTest('llama-cpp-python and gguf are needed for the engine tests')
    sys.path.insert(0, str(ROOT / 'tests'))
    from _tiny_gguf import write
    target = os.path.join(folder, 'target.gguf')
    small = os.path.join(folder, 'small.gguf')
    write(target, 1)
    write(small, 2)
    return target, small


class RealEngine(unittest.TestCase):
    PROMPT = 'the cat sat on the mat. the cat sat on the'

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.target, self.small = _tiny_models(self.folder.name)

    def _generate(self, mode, draft_path=None, tokens=4):
        from llama_cpp import Llama
        draft = gs.build_draft(mode, draft_path, tokens, 256, 1)
        kwargs = dict(model_path=self.target, n_ctx=256, verbose=False)
        if draft is not None:
            kwargs['draft_model'] = draft
        engine = Llama(**kwargs)
        spec = None
        if draft is not None:
            spec = gs.Speculation(engine, draft, mode, 'target.gguf', None)
            spec.begin()
        tokens_out = engine.tokenize(self.PROMPT.encode(), add_bos=True)
        out = []
        for token in engine.generate(tokens_out, temp=0.0, reset=True):
            out.append(int(token))
            if len(out) >= 32:
                break
        line = spec.finish() if spec else None
        return out, line

    def test_prompt_lookup_is_lossless_and_measured(self):
        plain, _ = self._generate('off')
        out, line = self._generate('lookup')
        self.assertEqual(out, plain)
        self.assertGreater(line['compared'], 0)
        self.assertLessEqual(line['accepted'], line['compared'])

    def test_a_same_weights_draft_is_fully_accepted(self):
        plain, _ = self._generate('off')
        out, line = self._generate('draft', self.target)
        self.assertEqual(out, plain)
        self.assertEqual(line['accepted'], line['compared'])
        self.assertGreater(line['compared'], 0)

    def test_an_unrelated_draft_changes_speed_not_output(self):
        plain, _ = self._generate('off')
        out, line = self._generate('draft', self.small)
        self.assertEqual(out, plain)
        self.assertLess(line['accepted'], line['compared'])



class WorkerProcess(unittest.TestCase):
    """The real worker subprocess: the flag reaches the child, output stays identical."""

    PROMPT = 'the cat sat on the mat. the cat sat on the'

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.target, _ = _tiny_models(self.folder.name)
        self.env = patch.dict(os.environ, {}, clear=False)
        self.env.start()
        self.addCleanup(self.env.stop)
        os.environ.pop('GROVE_GGUF_SPECULATIVE', None)
        os.environ['GROVE_GGUF_SPECULATION_LOG'] = os.path.join(self.folder.name, 'log.jsonl')
        self.addCleanup(os.environ.pop, 'GROVE_GGUF_SPECULATION_LOG', None)

    def _run(self, mode):
        from gguf_worker import GGUFWorker
        os.environ['GROVE_GGUF_SPECULATIVE'] = mode
        worker = GGUFWorker(self.target, n_ctx=256, memory_mib=4096)
        self.addCleanup(worker.close)
        text = worker(self.PROMPT, max_tokens=32, temperature=0)['choices'][0]['text']
        return text, worker.speculation, worker.speculation_totals()

    def test_lookup_through_the_worker_is_lossless_and_counted(self):
        plain, off, _ = self._run('off')
        self.assertEqual(off['mode'], 'off')
        text, plan, totals = self._run('lookup')
        self.assertEqual(plan['mode'], 'lookup')
        self.assertEqual(text, plain)
        self.assertEqual(totals['requests'], 1)
        self.assertGreater(totals['compared'], 0)


if __name__ == '__main__':
    unittest.main()
