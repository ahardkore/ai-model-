"""Expensive Windows-only live test: downloads the real runtime and model."""
import json
import os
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
