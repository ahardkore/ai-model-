"""Expensive Windows-only live test: downloads the real runtime and model."""
import json
import os
import shutil
import subprocess
import tarfile
import urllib.error
import urllib.request
from pathlib import Path
import sys
import tempfile
import time

# The test lives under packaging, while the application modules live at root.
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from windows_chat_jobs import WindowsChatJobs
import windows_ollama
import ollama88

if os.name != 'nt':
    raise SystemExit('This test requires Windows.')

root = Path(tempfile.mkdtemp(prefix='grove-live-model-'))
manager = WindowsChatJobs(root / 'jobs', timeout=2400)
token = manager.start_chat_model('ci-live', tempfile.TemporaryDirectory(), root / 'data', 'compact')
deadline = time.monotonic() + 2400
previous = None
while time.monotonic() < deadline:
    state = manager.get(token, 'ci-live')
    phase = state.get('progress', {}).get('phase')
    if phase != previous:
        print('setup phase:', phase, flush=True)
        previous = phase
    if state['state'] == 'done':
        if state.get('error'):
            raise SystemExit('Live setup failed: ' + state['error'])
        break
    time.sleep(5)
else:
    manager.get(token, 'ci-live', cancel=True)
    raise SystemExit('Live setup timed out')
marker = json.loads((root / 'data' / 'chat-model.json').read_text(encoding='utf8'))
if 'compact' not in marker.get('models', []):
    raise SystemExit('Model not registered')
try:
    windows_ollama.ensure(root / 'data')
    answer = ollama88.complete('qwen2.5:0.5b', 'Say hello in one short sentence.', '', [], max_tokens=64)
    if not answer.strip():
        raise SystemExit('Empty model answer')
    print('Real Windows model answered:', answer[:200], flush=True)
finally:
    if windows_ollama._runtime_job is not None:
        windows_ollama._runtime_job.close()

# Exercise the packaged dashboard with the downloaded model, not only the
# adapter. The archive is produced locally by our release builder.
repo = Path(__file__).resolve().parents[3]
if windows_ollama._runtime_job is not None:
    job = windows_ollama._runtime_job
    job.close()
    job.process.wait(timeout=15)
    windows_ollama._runtime_job = None
release = root / 'release'
subprocess.run([sys.executable, str(repo / 'ai-model-deliverables/packaging/build_release.py'),
                '--source', str(repo), '--version', '1.0.4', '--out', str(release)], check=True)
app = root / 'app'
app.mkdir()
with tarfile.open(release / 'grove-1.0.4.tar.gz') as archive:
    # This archive was produced from this checkout by the release builder.
    archive.extractall(app)
shutil.copyfile(repo / 'ai-model-deliverables/packaging/windows/settings.template.json', app / 'settings.json')
shutil.move(str(root / 'data'), str(app / 'grove-data'))
server = subprocess.Popen([sys.executable, 'dashboard.py'], cwd=app,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                          creationflags=subprocess.CREATE_NO_WINDOW)
try:
    for _ in range(120):
        if server.poll() is not None:
            raise SystemExit('Packaged dashboard exited during startup')
        try:
            with urllib.request.urlopen('http://127.0.0.1:8080/status', timeout=2) as response:
                status = json.load(response)
            break
        except OSError:
            time.sleep(1)
    else:
        raise SystemExit('Packaged dashboard did not start')
    if 'Grove Chat · compact' not in status['models']:
        raise SystemExit('Packaged dashboard did not register downloaded model')
    request = dict(action='writePassage', session='live-ci', model='Grove Chat · compact',
                   instruction='Write one short sentence about a garden.', notes='', excerpt='')
    req = urllib.request.Request('http://127.0.0.1:8080/api',
                                 data=json.dumps(request).encode('utf8'),
                                 headers={'X-Pi':'1', 'Content-Type':'application/json'})
    with urllib.request.urlopen(req, timeout=240) as response:
        result = json.load(response)
    if not result.get('passage', '').strip():
        raise SystemExit('Packaged dashboard returned no writing passage')
    print('Packaged Windows dashboard generated a passage:', result['passage'][:200], flush=True)
finally:
    server.terminate()
    server.wait(timeout=15)
