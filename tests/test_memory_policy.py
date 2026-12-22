"""Container RAM reporting without requiring a particular host cgroup layout."""
from pathlib import Path
import unittest
from unittest.mock import patch

import hardware
import memory_policy

MIB = 1024 * 1024


class MemoryPolicy(unittest.TestCase):
    def read_files(self, files):
        def read(path, *args, **kwargs):
            if str(path) not in files:
                raise FileNotFoundError(str(path))
            return str(files[str(path)])
        return patch.object(Path, 'read_text', read)

    def test_v2_headroom_and_no_input_mutation(self):
        host = {'MemTotal': 8192, 'MemAvailable': 6000}
        with self.read_files({'/sys/fs/cgroup/memory.max': 512*MIB,
                              '/sys/fs/cgroup/memory.current': 400*MIB}):
            self.assertEqual(memory_policy.effective_memory(host),
                             {'MemTotal': 512, 'MemAvailable': 112})
        self.assertEqual(host['MemTotal'], 8192)

    def test_v1_and_host_headroom_are_both_respected(self):
        with self.read_files({'/sys/fs/cgroup/memory/memory.limit_in_bytes': 2048*MIB,
                              '/sys/fs/cgroup/memory/memory.usage_in_bytes': 100*MIB}):
            self.assertEqual(memory_policy.effective_memory({'MemTotal': 4096, 'MemAvailable': 80}),
                             {'MemTotal': 2048, 'MemAvailable': 80})

    def test_nested_parent_can_be_tighter_than_child(self):
        files = {'/proc/self/cgroup': '0::/slice/job\n',
                 '/sys/fs/cgroup/slice/job/memory.max': 1024*MIB,
                 '/sys/fs/cgroup/slice/job/memory.current': 100*MIB,
                 '/sys/fs/cgroup/slice/memory.max': 2048*MIB,
                 '/sys/fs/cgroup/slice/memory.current': 2000*MIB}
        with self.read_files(files):
            self.assertEqual(memory_policy.effective_memory({'MemTotal': 8192, 'MemAvailable': 7000}),
                             {'MemTotal': 1024, 'MemAvailable': 48})

    def test_missing_unlimited_malformed_and_sentinel_limits(self):
        host = {'MemTotal': 4096, 'MemAvailable': 3000}
        for limit in ('max', 'invalid', '-1', '0', str(2**63-4096)):
            with self.subTest(limit=limit), self.read_files({'/sys/fs/cgroup/memory.max': limit}):
                self.assertEqual(memory_policy.effective_memory(host), host)
        with self.read_files({}):
            self.assertEqual(memory_policy.effective_memory({}), {})

    def test_usage_over_limit_and_missing_usage(self):
        files = {'/sys/fs/cgroup/memory.max': 256*MIB,
                 '/sys/fs/cgroup/memory.current': 300*MIB}
        with self.read_files(files):
            self.assertEqual(memory_policy.effective_memory({'MemTotal': 1024, 'MemAvailable': 800}),
                             {'MemTotal': 256, 'MemAvailable': 0})
        del files['/sys/fs/cgroup/memory.current']
        with self.read_files(files):
            self.assertEqual(memory_policy.effective_memory({'MemTotal': 1024, 'MemAvailable': 800}),
                             {'MemTotal': 256, 'MemAvailable': 256})

    def test_membership_cannot_escape_common_mount(self):
        with self.read_files({'/proc/self/cgroup': '0::/../../elsewhere\n'}):
            groups = list(memory_policy._groups())
        self.assertEqual(len(groups), 2)
        self.assertNotIn('..', str(groups))

    def test_hardware_suggestion_uses_effective_not_host_ram(self):
        with self.read_files({'/proc/meminfo': 'MemTotal: 8388608 kB\nMemAvailable: 7340032 kB\n',
                              '/sys/fs/cgroup/memory.max': 512*MIB,
                              '/sys/fs/cgroup/memory.current': 256*MIB}):
            result = hardware.report()
        self.assertEqual(result['memory_mib']['MemAvailable'], 256)
        self.assertEqual(result['host_memory_mib']['MemTotal'], 8192)
        self.assertIn('--width 32 --context 32', result['suggested_training_flags'])


if __name__ == '__main__':
    unittest.main()
