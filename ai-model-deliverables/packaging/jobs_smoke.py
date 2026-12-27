"""Run with the INSTALLED interpreter: a supervised chat-model job, end to end.

Covers what previously failed on Windows: `BookJobs` starts `job_supervisor.py`,
the supervisor takes the job lock itself, `chat_model_worker.py` talks to a local
Ollama and registers the model. A tiny local server stands in for Ollama, so the
test needs no network and downloads nothing.
"""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
import sys
import tempfile
import threading
import time
from pathlib import Path

app = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(app))

import book_jobs  # noqa: E402  (needs the installed app on sys.path)


class FakeOllama(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path != '/api/version':
            self.send_error(404)
            return
        body = json.dumps({'version': '0.0.0-smoke'}).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path != '/api/pull':
            self.send_error(404)
            return
        self.rfile.read(int(self.headers.get('Content-Length') or 0))
        events = [{'status': 'pulling manifest'}, {'status': 'success'}]
        payload = b''.join(json.dumps(event).encode() + b'\n' for event in events)
        self.send_response(200)
        self.send_header('Content-Type', 'application/x-ndjson')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


try:
    server = HTTPServer(('127.0.0.1', 11434), FakeOllama)
except OSError:
    print('Port 11434 is in use; assuming a real Ollama, so the job smoke test is skipped.')
    raise SystemExit(0)
threading.Thread(target=server.serve_forever, daemon=True).start()
try:
    with tempfile.TemporaryDirectory() as root_dir:
        root = Path(root_dir)
        jobs = book_jobs.BookJobs(timeout=120, root=root / 'chat-model-jobs')
        # _start owns the upload folder and cleans it up itself.
        token = jobs.start_chat_model('smoke', tempfile.TemporaryDirectory(), root, 'compact')
        deadline = time.monotonic() + 120
        payload = {}
        while time.monotonic() < deadline:
            payload = jobs.get(token, 'smoke')
            if payload.get('state') == 'done':
                break
            time.sleep(.05)
        assert payload.get('state') == 'done', payload
        assert 'compact' in (root / 'chat-model.json').read_text(encoding='utf8'), payload
finally:
    server.shutdown()
    server.server_close()
print('Supervised chat-model setup job passed.')
