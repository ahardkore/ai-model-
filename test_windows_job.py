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


if __name__ == '__main__':
    unittest.main()
