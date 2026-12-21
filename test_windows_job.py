import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

from windows_job import WindowsJob


class WindowsJobs(unittest.TestCase):
    def test_rejects_non_windows(self):
        if os.name != 'nt':
            with self.assertRaises(OSError):
                WindowsJob()

    @unittest.skipUnless(os.name == 'nt', 'requires Windows job objects')
    def test_closing_job_kills_worker_and_child(self):
        # A cooperating trusted worker starts a descendant only after assignment.
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / 'worker.py'
            pidfile = Path(folder) / 'pids.txt'
            script.write_text('''import os,subprocess,sys,time\nfrom windows_job import wait_for_authorization\nwait_for_authorization()\np = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])\nopen(sys.argv[1], 'w').write(str(os.getpid())+' '+str(p.pid))\ntime.sleep(120)\n''', encoding='utf8')
            env = os.environ.copy()
            env['PYTHONPATH'] = str(Path(__file__).resolve().parent)
            with WindowsJob() as job:
                proc = job.start([sys.executable, str(script), str(pidfile)], env=env,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                for _ in range(100):
                    if pidfile.exists() and pidfile.stat().st_size:
                        break
                    if proc.poll() is not None:
                        self.fail('worker exited before creating child')
                    time.sleep(.1)
                else:
                    self.fail('worker did not start')
                pids = [int(x) for x in pidfile.read_text().split()]
            proc.wait(timeout=10)
            import ctypes
            from ctypes import wintypes
            kernel = ctypes.WinDLL('kernel32', use_last_error=True)
            kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            kernel.OpenProcess.restype = wintypes.HANDLE
            kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
            kernel.WaitForSingleObject.restype = wintypes.DWORD
            kernel.CloseHandle.argtypes = [wintypes.HANDLE]
            for pid in pids:
                handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
                if handle:
                    try:
                        self.assertEqual(kernel.WaitForSingleObject(handle, 10000), 0, f'process {pid} survived')
                    finally:
                        kernel.CloseHandle(handle)


    @unittest.skipUnless(os.name == 'nt', 'requires Windows job objects')
    def test_abrupt_owner_exit_kills_worker(self):
        with tempfile.TemporaryDirectory() as folder:
            worker = Path(folder) / 'worker.py'
            owner = Path(folder) / 'owner.py'
            pidfile = Path(folder) / 'pid.txt'
            worker.write_text("import os,sys,time\nfrom windows_job import wait_for_authorization\nwait_for_authorization()\nopen(sys.argv[1], 'w').write(str(os.getpid()))\ntime.sleep(120)\n", encoding='utf8')
            owner.write_text("import os,sys,time\nfrom pathlib import Path\nfrom windows_job import WindowsJob\nj=WindowsJob()\np=j.start([sys.executable, sys.argv[1], sys.argv[2]])\nfor _ in range(200):\n if Path(sys.argv[2]).exists() and Path(sys.argv[2]).stat().st_size: os._exit(0)\n if p.poll() is not None: os._exit(2)\n time.sleep(.05)\nos._exit(3)\n", encoding='utf8')
            env = os.environ.copy()
            env['PYTHONPATH'] = str(Path(__file__).resolve().parent)
            result = subprocess.run([sys.executable, str(owner), str(worker), str(pidfile)],
                                    env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
            self.assertEqual(result.returncode, 0)
            pid = int(pidfile.read_text())
            import ctypes
            from ctypes import wintypes
            kernel = ctypes.WinDLL('kernel32', use_last_error=True)
            kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            kernel.OpenProcess.restype = wintypes.HANDLE
            kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
            kernel.WaitForSingleObject.restype = wintypes.DWORD
            kernel.CloseHandle.argtypes = [wintypes.HANDLE]
            handle = kernel.OpenProcess(0x00100000, False, pid)
            if handle:
                try:
                    self.assertEqual(kernel.WaitForSingleObject(handle, 10000), 0, 'worker survived owner exit')
                finally:
                    kernel.CloseHandle(handle)


    @unittest.skipUnless(os.name == 'nt', 'requires Windows job objects')
    def test_memory_and_process_limits(self):
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / 'limited.py'
            script.write_text("from windows_job import wait_for_authorization\nimport ctypes,subprocess,sys\nwait_for_authorization()\nk=ctypes.WinDLL('kernel32',use_last_error=True)\nk.VirtualAlloc.restype=ctypes.c_void_p\np=k.VirtualAlloc(None,256*1024*1024,0x3000,4)\nif p: sys.exit(2)\ntry:\n subprocess.Popen([sys.executable,'-c','pass'])\nexcept OSError:\n sys.exit(0)\nsys.exit(3)\n", encoding='utf8')
            env = os.environ.copy()
            env['PYTHONPATH'] = str(Path(__file__).resolve().parent)
            with WindowsJob(memory_bytes=100 * 1024 * 1024, cpu_seconds=30, max_processes=1) as job:
                proc = job.start([sys.executable, str(script)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self.assertEqual(proc.wait(timeout=15), 0)


    @unittest.skipUnless(os.name == 'nt', 'requires Windows job objects')
    def test_cpu_time_limit_terminates_busy_worker(self):
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / 'busy.py'
            script.write_text("from windows_job import wait_for_authorization\nwait_for_authorization()\nwhile True: pass\n", encoding='utf8')
            env = os.environ.copy()
            env['PYTHONPATH'] = str(Path(__file__).resolve().parent)
            with WindowsJob(memory_bytes=100 * 1024 * 1024, cpu_seconds=2, max_processes=1) as job:
                proc = job.start([sys.executable, str(script)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self.assertNotEqual(proc.wait(timeout=20), 0)


if __name__ == '__main__':
    unittest.main()
