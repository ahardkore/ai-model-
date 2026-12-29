"""Memory safety valves: Ollama admission, idle engine release, Windows guards.

Regression context: on a modest Windows machine, startup autotune could
raise the Ollama context to 16384-32768 tokens (KV cache alone ~1-2 GiB for
mid-size models), and interactive chat would load a multi-GiB model onto a
host without the free RAM for it. The result was swap thrashing that froze
the desktop and timed the conversation out after a couple of prompts.
"""
import os
import sys
import types
import unittest
from unittest import mock

import gguf_worker
import job_supervisor
import model_lifecycle
from assistant import Assistant


def _assistant():
    return Assistant({'models': {}, 'profiles': {'Default': ''}}, ':memory:')


class OllamaMemoryAdmission(unittest.TestCase):
    def setUp(self):
        self.bot = _assistant()

    def test_refuses_known_model_when_free_ram_is_below_its_minimum(self):
        # qwen2.5:14b ('large') publishes a 16 GiB minimum.
        with mock.patch('memory_policy.host_memory', return_value={'MemAvailable': 6000}):
            error = self.bot._ollama_memory_error('ollama:qwen2.5:14b')
        self.assertIsNotNone(error)
        self.assertIn('qwen2.5:14b', error)
        self.assertIn('16384', error)
        self.assertIn('6000', error)

    def test_allows_when_free_ram_covers_the_minimum(self):
        with mock.patch('memory_policy.host_memory', return_value={'MemAvailable': 20000}):
            self.assertIsNone(self.bot._ollama_memory_error('ollama:qwen2.5:14b'))

    def test_unknown_tag_is_the_operators_call(self):
        with mock.patch('memory_policy.host_memory', return_value={'MemAvailable': 256}):
            self.assertIsNone(self.bot._ollama_memory_error('ollama:some-custom-model:latest'))

    def test_unmeasured_host_never_blocks_chat(self):
        with mock.patch('memory_policy.host_memory', return_value={}):
            self.assertIsNone(self.bot._ollama_memory_error('ollama:qwen2.5:0.5b'))

    def test_model_answer_raises_before_touching_the_runtime(self):
        self.bot.cfg['models']['Big'] = 'ollama:qwen2.5:14b'
        with mock.patch('memory_policy.host_memory', return_value={'MemAvailable': 1024}):
            with self.assertRaisesRegex(ValueError, 'free RAM'):
                self.bot._model_answer('Big', 'hello', '', [], 'Default', '')


class IdleReleaseDefaults(unittest.TestCase):
    def test_explicit_env_always_wins(self):
        with mock.patch.dict(os.environ, {'GROVE_MODEL_IDLE_SECONDS': '0'}):
            with mock.patch('low_power.modest', return_value=True):
                self.assertEqual(model_lifecycle.idle_seconds(), 0)
        with mock.patch.dict(os.environ, {'GROVE_MODEL_IDLE_SECONDS': '120'}):
            with mock.patch('low_power.modest', return_value=False):
                self.assertEqual(model_lifecycle.idle_seconds(), 120)
        with mock.patch.dict(os.environ, {'GROVE_MODEL_IDLE_SECONDS': 'junk'}):
            self.assertEqual(model_lifecycle.idle_seconds(), 0)
        with mock.patch.dict(os.environ, {'GROVE_MODEL_IDLE_SECONDS': '999999'}):
            self.assertEqual(model_lifecycle.idle_seconds(), 0)

    def test_modest_hosts_release_after_five_idle_minutes_by_default(self):
        env = {k: v for k, v in os.environ.items() if k != 'GROVE_MODEL_IDLE_SECONDS'}
        with mock.patch.dict(os.environ, env, clear=True):
            with mock.patch('low_power.modest', return_value=True):
                self.assertEqual(model_lifecycle.idle_seconds(), 300)
            with mock.patch('low_power.modest', return_value=False):
                self.assertEqual(model_lifecycle.idle_seconds(), 0)


class WindowsWorkerGuards(unittest.TestCase):
    def test_memory_limit_is_a_noop_without_the_resource_module(self):
        # Windows has no `resource` module: the GGUF worker must still start.
        with mock.patch.dict(sys.modules, {'resource': None}):
            self.assertFalse(gguf_worker._apply_memory_limit(2048 * 1024 * 1024))

    def test_memory_limit_applies_where_supported(self):
        calls = []
        stub = types.ModuleType('resource')
        stub.RLIMIT_AS = 9
        stub.setrlimit = lambda kind, limits: calls.append((kind, limits))
        with mock.patch.dict(sys.modules, {'resource': stub}):
            self.assertTrue(gguf_worker._apply_memory_limit(12345))
        self.assertEqual(calls, [(9, (12345, 12345))])

    def test_parent_death_is_a_noop_on_windows(self):
        # No PR_SET_PDEATHSIG there; supervisor-spawned workers are bound by
        # a kill-on-close job object instead (worker_job_object).
        with mock.patch.object(job_supervisor.os, 'name', 'nt'):
            self.assertIsNone(job_supervisor.worker_parent_death(424242))


if __name__ == '__main__':
    unittest.main()
