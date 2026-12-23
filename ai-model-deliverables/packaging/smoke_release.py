"""Smoke-test an extracted/installed release using only its own imports and data."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen


def check(app,python):
    app=Path(app).resolve()
    python=str(Path(python).resolve())
    env=dict(os.environ,PYTHONPATH='',OPENBLAS_NUM_THREADS='1',GROVE_IDLE_SECONDS='60')
    # Assert actual cross-process exclusion, including on the Windows runner.
    with tempfile.TemporaryDirectory() as folder:
        lock=Path(folder)/'smoke.lock'
        child="import file_locks as f;import sys;p=open(sys.argv[1],'a');f.flock(p,f.LOCK_EX|f.LOCK_NB)"
        parent="import file_locks as f,subprocess,sys;p=open(sys.argv[1],'a');f.flock(p,f.LOCK_EX);r=subprocess.run([sys.executable,'-X','utf8','-c',sys.argv[2],sys.argv[1]],capture_output=True);assert r.returncode!=0;assert b'BlockingIOError' in r.stderr"
        subprocess.run([python,'-X','utf8','-c',parent,str(lock),child],cwd=app,env=env,check=True)
    subprocess.run([python,'-X','utf8','-c',"import geo32;assert geo32.lookup('capital of Japan')==['Tokyo'];import autonomy_settings,book_jobs,studio,daily_improvement"],cwd=app,env=env,check=True)
    with tempfile.TemporaryFile() as log:
        process=subprocess.Popen([python,'-X','utf8','-B','dashboard.py'],cwd=app,env=env,stdout=log,stderr=log)
        try:
            for attempt in range(60):
                if process.poll() is not None:raise RuntimeError('Packaged dashboard exited before readiness')
                try:
                    with urlopen('http://127.0.0.1:8080/status',timeout=2) as response:
                        assert isinstance(json.load(response),dict)
                    break
                except OSError:time.sleep(1)
            else:raise RuntimeError('Packaged dashboard readiness timeout')
            for route in ('/','/assets/shared.js','/assets/applications.js','/assets/activity.js','/assets/autonomy_settings.js','/assets/dashboard.css'):
                with urlopen('http://127.0.0.1:8080'+route,timeout=5) as response:
                    assert response.status==200 and response.read(),route
            for route in ('/activity','/autonomy/settings'):
                with urlopen('http://127.0.0.1:8080'+route,timeout=5) as response:
                    data=json.load(response)
                    assert isinstance(data,dict) and 'error' not in data,(route,data)
            print('Packaged dashboard, assets, settings, monitoring, geography and process locks passed.')
        except BaseException:
            log.seek(0)
            print(log.read().decode('utf8','replace'),file=sys.stderr)
            raise
        finally:
            process.terminate()
            try:process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill();process.wait()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app',required=True)
    parser.add_argument('--python',default=sys.executable)
    args=parser.parse_args()
    check(args.app,args.python)
