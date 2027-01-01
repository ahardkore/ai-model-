"""Guided worker setup: self-extracting single-command installer, no embedded secrets."""
import base64
import io
import json
import os
import subprocess
import tarfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from cluster_setup import WORKER_FILES, guided_installer, worker_launcher


def read_installer(raw):
    text = raw.decode('utf8') if isinstance(raw, bytes) else raw
    marker = '__GROVE_PAYLOAD_BELOW__\n'
    assert marker in text, 'missing embedded payload'
    head, encoded = text.split(marker, 1)
    with tarfile.open(fileobj=io.BytesIO(base64.b64decode(encoded.strip())), mode='r:gz') as archive:
        files = {name: archive.extractfile(name).read().decode()
                 for name in archive.getnames()}
        modes = {name: archive.getmember(name).mode for name in archive.getnames()}
    return head, files, modes


class GuidedInstaller(unittest.TestCase):
    def test_single_command_installer_and_no_credentials(self):
        raw = guided_installer(dict(id='pi-one', host='pi-one.local', port=8091,
                                    backend='ollama', model='qwen3:8b',
                                    test_image='grove-test:latest', start=True))
        head, files, modes = read_installer(raw)
        self.assertEqual(set(files), set(WORKER_FILES) | {'setup-worker.sh', 'START-HERE.txt'})
        self.assertEqual(modes['setup-worker.sh'], 0o755)
        self.assertIn('grove-worker-pi-one', head)
        self.assertIn('exec sh setup-worker.sh "$@"', head)
        self.assertIn('base64 -d', head)
        self.assertNotIn('python3', head)
        launcher = files['setup-worker.sh']
        self.assertIn('cd "$(dirname "$0")"', launcher)
        self.assertIn("--id pi-one --host pi-one.local --port 8091 --backend ollama", launcher)
        self.assertIn('--model qwen3:8b', launcher)
        self.assertIn('--test-image grove-test:latest', launcher)
        self.assertNotIn('--prepare-only', launcher)
        self.assertIn('sh setup-worker.sh', files['START-HERE.txt'])
        for name in WORKER_FILES:
            self.assertEqual(files[name], (Path(guided_installer.__globals__['HERE']) / name).read_text())
        visible = head + launcher + files['START-HERE.txt']
        self.assertNotIn('TOKEN=', visible)
        self.assertNotIn('BEGIN PRIVATE KEY', visible)

    def test_quotes_arguments_and_prepare_only(self):
        raw = guided_installer(dict(id='pi-two', host='192.168.1.8', port=9000,
                                    backend='native', model='tiny 3b', start=False))
        head, files, _ = read_installer(raw)
        self.assertIn('grove-worker-pi-two', head)
        self.assertIn("--model 'tiny 3b'", files['setup-worker.sh'])
        self.assertIn('--prepare-only', files['setup-worker.sh'])
        self.assertIn('--backend native', files['setup-worker.sh'])

    def test_installer_runs_one_line_and_reaches_setup(self):
        raw = guided_installer(dict(id='pi-one', host='pi-one.local', port=8091,
                                    model='tiny 3b', start=True))
        with TemporaryDirectory() as folder:
            base = Path(folder)
            home = base / 'home'
            home.mkdir()
            (base / 'grove-worker-pi-one.sh').write_bytes(raw)
            bindir = base / 'bin'
            bindir.mkdir()
            stub = bindir / 'python3'
            stub.write_text('#!/bin/sh\nfor arg in "$@"; do printf "[%s]" "$arg"; done\n')
            stub.chmod(0o755)
            env = dict(os.environ, HOME=str(home), PATH=str(bindir) + os.pathsep + os.environ['PATH'])
            result = subprocess.run(['sh', 'grove-worker-pi-one.sh'],
                                    cwd=str(base), env=env, capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout,
                             '[cluster_setup.py][worker][--id][pi-one][--host][pi-one.local]'
                             '[--port][8091][--backend][ollama][--model][tiny 3b]')
            self.assertTrue((home / 'grove-worker-pi-one' / 'START-HERE.txt').exists())

    def test_launcher_forwards_extra_arguments(self):
        script = worker_launcher(dict(id='pi-one', host='pi-one.local', start=True))
        with TemporaryDirectory() as folder:
            base = Path(folder)
            (base / 'setup-worker.sh').write_text(script)
            (base / 'setup-worker.sh').chmod(0o755)
            bindir = base / 'bin'
            bindir.mkdir()
            stub = bindir / 'python3'
            stub.write_text('#!/bin/sh\nfor arg in "$@"; do printf "[%s]" "$arg"; done\n')
            stub.chmod(0o755)
            env = dict(os.environ, PATH=str(bindir) + os.pathsep + os.environ['PATH'])
            result = subprocess.run(['sh', str(base / 'setup-worker.sh'), '--prepare-only'],
                                    cwd='/tmp', env=env, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout,
                         '[cluster_setup.py][worker][--id][pi-one][--host][pi-one.local]'
                         '[--port][8091][--backend][ollama][--prepare-only]')

    def test_rejects_invalid_options(self):
        base = dict(id='pi-one', host='pi-one.local')
        for change in ({'id': 'Bad_Id'}, {'host': 'evil.example/inject'}, {'port': 0},
                       {'port': '8091'}, {'backend': 'shell'}, {'model': 'a' * 201},
                       {'test_image': 'bad image'}, {'start': 'yes'},
                       {'backend': 'native', 'test_image': 'grove-test:latest'},
                       {'backend': 'native', 'model': ''}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                guided_installer(dict(base, **change))


class DashboardEndpoint(unittest.TestCase):
    def setUp(self):
        import dashboard
        from assistant import Assistant
        from studio import Studio
        self.dashboard = dashboard
        self.folder = TemporaryDirectory(prefix='grove-package-')
        root = Path(self.folder.name)
        self.dashboard.args = SimpleNamespace(preview=False)
        self.dashboard.cfg = dict(models={}, profiles={'Default': ''}, knowledge={},
                                  packs_db=str(root / 'packs.db'), studio_index=str(root / 'documents.db'))
        self.dashboard.bot = Assistant(self.dashboard.cfg, str(root / 'assistant.db'))
        self.dashboard.studio = Studio(root, self.dashboard.cfg, False)
        self.dashboard.timings = []
        self.server = dashboard.BoundedHTTPServer(('127.0.0.1', 0), dashboard.Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = 'http://127.0.0.1:' + str(self.server.server_port)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.dashboard.bot.release_engine()
        self.folder.cleanup()

    def get(self, path):
        headers = {'Host': '127.0.0.1:8080'}
        if getattr(self.dashboard, 'preview_token', ''):
            headers['Authorization'] = 'Basic ' + base64.b64encode(
                ('grove:' + self.dashboard.preview_token).encode()).decode()
        request = urllib.request.Request(self.base + path, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, dict(response.headers), response.read()
        except urllib.error.HTTPError as error:
            return error.code, dict(error.headers), error.read()

    def test_local_setup_file_download_and_validation(self):
        path = ('/cluster/worker-setup.sh?id=pi-one&host=pi-one.local&port=8091'
                '&backend=ollama&model=qwen3:8b&start=0')
        code, headers, body = self.get(path)
        self.assertEqual(code, 200)
        self.assertEqual(headers['Content-Type'], 'application/x-shellscript')
        self.assertEqual(headers['Cache-Control'], 'no-store')
        self.assertIn('grove-worker-pi-one.sh', headers['Content-Disposition'])
        head, files, _ = read_installer(body)
        self.assertIn('grove-worker-pi-one', head)
        self.assertIn('--prepare-only', files['setup-worker.sh'])

        code, _, body = self.get('/cluster/worker-setup.sh?id=Bad_Id&host=pi-one.local')
        self.assertEqual(code, 400)
        self.assertIn('worker id', json.loads(body)['error'])

        code, _, body = self.get('/cluster/worker-setup.sh?id=pi-one&host=pi-one.local&port=abc')
        self.assertEqual(code, 400)
        self.assertIn('port', json.loads(body)['error'])

        code, _, body = self.get('/cluster/worker-setup.sh?id=pi-one&host=pi-one.local&shell=1')
        self.assertEqual(code, 400)
        self.assertIn('Unknown worker setup option', json.loads(body)['error'])

    def test_missing_payload_file_is_reported_not_dropped(self):
        # A Grove folder missing a worker payload file must answer with a
        # diagnosable JSON error, not drop the connection mid-request
        # (which browsers surface only as a connection failure).
        import cluster_setup
        original = cluster_setup.WORKER_FILES
        cluster_setup.WORKER_FILES = original + ('no-such-worker-file.py',)
        self.addCleanup(setattr, cluster_setup, 'WORKER_FILES', original)
        code, _, body = self.get('/cluster/worker.zip')
        self.assertEqual(code, 500)
        self.assertIn('no-such-worker-file.py', json.loads(body)['error'])
        code, _, body = self.get('/cluster/worker-setup.sh?id=pi-one&host=pi-one.local')
        self.assertEqual(code, 500)
        self.assertIn('no-such-worker-file.py', json.loads(body)['error'])

    def test_preview_blocks_setup_file(self):
        self.dashboard.args = SimpleNamespace(preview=True)
        self.dashboard.preview_token = 'preview-test-token'
        code, _, body = self.get('/cluster/worker-setup.sh?id=pi-one&host=pi-one.local')
        self.assertEqual(code, 403)
        self.assertIn('shared preview', json.loads(body)['error'])


    def post(self, path, body, headers=None, raw=False):
        all_headers = {'Host': '127.0.0.1:8080'}
        if headers:
            all_headers.update(headers)
        data = body if raw else json.dumps(body).encode()
        request = urllib.request.Request(self.base + path, data=data, headers=all_headers, method='POST')
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.status, dict(response.headers), response.read()
        except urllib.error.HTTPError as error:
            return error.code, dict(error.headers), error.read()

    def action(self, action, **extra):
        payload = dict(action=action, session='owner')
        payload.update(extra)
        return self.post('/api', payload, {'X-Pi': '1'})

    def test_backup_create_download_upload_verify(self):
        (Path(self.folder.name) / 'note.txt').write_text('backup me')
        code, _, body = self.action('createBackup')
        self.assertEqual(code, 200, body)
        result = json.loads(body)
        self.assertTrue(result['file'].startswith('grove-backup-'))
        self.assertGreaterEqual(result['files'], 1)
        backup_file = Path(self.folder.name) / 'backups' / result['file']
        self.assertTrue(backup_file.is_file())
        code, _headers, raw = self.get('/backup/download?file=' + result['file'])
        self.assertEqual(code, 200)
        self.assertTrue(raw.startswith(b'PK'))
        code, _, body = self.post('/backup/upload', b'not a zip', {'X-Pi': '1', 'X-Session': 'owner'}, raw=True)
        self.assertEqual(code, 400, body)
        self.assertIn('zip', json.loads(body)['error'])
        code, _, body = self.post('/backup/upload', backup_file.read_bytes(), {'X-Pi': '1', 'X-Session': 'owner'}, raw=True)
        self.assertEqual(code, 200, body)
        staging = json.loads(body)['staging']
        code, _, body = self.action('restoreBackup', staging=staging)
        self.assertEqual(code, 400)
        self.assertIn('confirmation', json.loads(body)['error'])
        code, _, body = self.action('restoreBackup', staging='restored-nope', confirm=True)
        self.assertEqual(code, 400)

    def test_backup_download_missing_and_preview(self):
        code, _, body = self.get('/backup/download?file=grove-backup-nope.zip')
        self.assertEqual(code, 404)
        self.dashboard.args = SimpleNamespace(preview=True)
        self.dashboard.preview_token = 'preview-test-token'
        code, _, body = self.get('/backup/download?file=grove-backup-nope.zip')
        self.assertEqual(code, 403)
        self.assertIn('shared preview', json.loads(body)['error'])


class SkewHandshake(unittest.TestCase):
    def test_payload_status_and_version(self):
        from cluster_setup import grove_version, payload_status
        with TemporaryDirectory() as folder:
            base = Path(folder)
            status = payload_status(base)
            self.assertFalse(status['complete'])
            self.assertEqual(status['total'], len(WORKER_FILES))
            self.assertEqual(len(status['missing']), 10)  # bounded reporting
            for name in WORKER_FILES:
                if name != 'VERSION':
                    (base / name).touch()
            self.assertEqual(payload_status(base)['missing'], ['VERSION'])
            (base / 'VERSION').touch()
            self.assertEqual(payload_status(base), dict(complete=True, missing=[], total=len(WORKER_FILES)))
            self.assertEqual(grove_version(base), 'unknown')
            (base / 'VERSION').write_text('9.9.9-test\n')
            self.assertEqual(grove_version(base), '9.9.9-test')

    def test_doctor_reports_payload_completeness(self):
        import grove_doctor
        report = grove_doctor.collect(probe=False)
        self.assertTrue(report['worker_payload']['complete'])
        self.assertEqual(report['worker_payload']['missing'], [])
        broken = dict(report, worker_payload=dict(complete=False, missing=['lamq88.py'], total=1))
        keys = [item['key'] for item in grove_doctor.recommend(broken)]
        self.assertIn('worker_payload', keys)

    def test_check_workers_warns_on_version_and_payload_skew(self):
        from unittest.mock import patch
        import network_workers
        worker = {'id': 'pi-one', 'url': 'https://pi-one.local:8091',
                  'token_env': 'GROVE_WORKER_TOKEN_PI_ONE'}

        def run_check(caps):
            class FakeCluster:
                def __init__(self, inventory, state):
                    self.workers = [worker]

                def request(self, item, path, monitor=False):
                    return caps
            with TemporaryDirectory() as folder:
                root = Path(folder)
                (root / 'cluster.json').write_text(json.dumps({'workers': [worker]}))
                with patch('cluster_client.Cluster', FakeCluster):
                    return network_workers.check(root)

        caps = dict(protocol=1, grove_version='0.0.0-old', busy=False, paused=False, tests=False,
                    models=[], host={}, payload=dict(complete=False, missing=['lamq88.py']))
        result = run_check(caps)['workers'][0]
        self.assertEqual(result['state'], 'reachable')
        self.assertFalse(result['payload_complete'])
        self.assertEqual(result['grove_version'], '0.0.0-old')
        joined = ' '.join(result['warnings'])
        self.assertIn('differs from coordinator', joined)
        self.assertIn('lamq88.py', joined)

        own = Path(__file__).resolve().parent.parent.joinpath('VERSION').read_text().strip()
        caps = dict(protocol=1, grove_version=own, busy=False, paused=False, tests=True,
                    models=['qwen3:8b'], host={'cpus': 4},
                    payload=dict(complete=True, missing=[]))
        result = run_check(caps)['workers'][0]
        self.assertTrue(result['payload_complete'])
        self.assertNotIn('warnings', result)

    def test_doctor_dashboard_summary_shape(self):
        from unittest.mock import patch
        import grove_doctor
        grove_doctor._doctor_cache.clear()
        self.addCleanup(grove_doctor._doctor_cache.clear)
        fake = dict(worker_payload=dict(complete=False, missing=['x.py'], total=1))
        with patch('grove_doctor.collect', return_value=fake):
            summary = grove_doctor.dashboard_summary()
        self.assertFalse(summary['payload_complete'])
        self.assertEqual(summary['payload_missing'], ['x.py'])
        self.assertIsInstance(summary['recommendations'], list)
        self.assertIn('worker_payload', [item['key'] for item in summary['recommendations']])

    def test_restart_detection_compares_snapshot_mtimes(self):
        import dashboard_assets
        self.assertFalse(dashboard_assets.restart_needed())
        path = next(iter(dashboard_assets.snapshot_mtimes))
        original = dashboard_assets.snapshot_mtimes[path]
        dashboard_assets.snapshot_mtimes[path] = original - 1
        self.addCleanup(dashboard_assets.snapshot_mtimes.__setitem__, path, original)
        self.assertTrue(dashboard_assets.restart_needed())
