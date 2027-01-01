"""One-command owner enrollment, private credentials, and real loopback TLS."""
import json
import os
from pathlib import Path
import shutil
import ssl
import stat
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch
import zipfile

from cluster_setup import setup_worker, import_worker, configure_plan, bundle, WORKER_FILES
from cluster_client import Cluster, worker_token
from cluster_worker import Worker, WorkerServer, make_handler


@unittest.skipUnless(shutil.which('openssl'),'OpenSSL is needed for local enrollment certificate generation')
class Enrollment(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.worker_home=self.root/'worker-home';self.coordinator_home=self.root/'coordinator-home'
        self.join=setup_worker('pi-test','127.0.0.1',8091,self.worker_home,['installed-model'],enable=False)
        self.inventory=self.root/'cluster.json'

    def test_setup_is_private_and_idempotent(self):
        first=self.join.read_bytes()
        self.assertEqual(stat.S_IMODE(self.join.stat().st_mode),0o600)
        setup_worker('pi-test','127.0.0.1',8091,self.worker_home,['installed-model'],enable=False)
        self.assertEqual(self.join.read_bytes(),first)
        unit=self.worker_home/'.config/systemd/user/grove-worker-pi-test.service'
        self.assertIn('EnvironmentFile=',unit.read_text())
        self.assertNotIn(json.loads(first)['token'],unit.read_text())
        # Path settings must be bare: systemd does not strip quotes on
        # WorkingDirectory=/EnvironmentFile= and rejects the unit with
        # "path is not absolute" (seen on a real Zero W setup).
        for line in unit.read_text().splitlines():
            if line.startswith(('WorkingDirectory=', 'EnvironmentFile=')):
                self.assertFalse(line.split('=', 1)[1].startswith('"'), line)
                self.assertTrue(line.split('=', 1)[1].startswith('/'), line)
        with self.assertRaises(ValueError):
            setup_worker('pi-test','different.local',8091,self.worker_home,enable=False)

    def test_import_saves_no_secret_in_inventory_and_reads_it_without_shell_eval(self):
        self.assertEqual(import_worker(self.join,self.inventory,self.coordinator_home),'pi-test')
        token=json.loads(self.join.read_text())['token']
        self.assertNotIn(token,self.inventory.read_text())
        with patch('cluster_client.Path.home',return_value=self.coordinator_home),patch.dict(os.environ,{},clear=True):
            self.assertEqual(worker_token('GROVE_WORKER_TOKEN_PI_TEST'),token)
        self.assertEqual(stat.S_IMODE((self.coordinator_home/'.config/grove/cluster.env').stat().st_mode),0o600)
        import_worker(self.join,self.inventory,self.coordinator_home)
        self.assertEqual(len(json.loads(self.inventory.read_text())['workers']),1)

    def test_import_rejects_changed_identity_instead_of_silently_rotating(self):
        import_worker(self.join,self.inventory,self.coordinator_home)
        data=json.loads(self.join.read_text());data['token']='z'*48
        self.join.write_text(json.dumps(data))
        with self.assertRaises(ValueError):import_worker(self.join,self.inventory,self.coordinator_home)

    def test_configure_preserves_existing_tasks(self):
        plan=self.root/'improvement.json';tasks=[{'goal':'existing task','targets':['a.py']}]
        plan.write_text(json.dumps({'tasks':tasks,'max_attempts':2}))
        configure_plan(plan,self.inventory,'installed-model',True)
        data=json.loads(plan.read_text())
        self.assertEqual(data['tasks'],tasks)
        self.assertEqual(data['max_attempts'],2)
        self.assertEqual(data['cluster']['model'],'installed-model')
        self.assertTrue(data['cluster']['tests'])

    def test_generated_certificate_is_verified_by_real_loopback_client(self):
        # Obtain a local listener first so the exported enrollment has its actual port.
        state=self.root/'tls-worker'
        worker=Worker(state,['installed-model'],inference=lambda *a,**kw:'TLS synthetic response')
        worker.capabilities=lambda:dict(protocol=1,durable_jobs=True,tests=False,models=['installed-model'],busy=False,paused=False,host={})
        data=json.loads(self.join.read_text())
        server=WorkerServer(('127.0.0.1',0),make_handler(worker,data['token']))
        data['url']='https://127.0.0.1:'+str(server.server_port)
        self.join.write_text(json.dumps(data))
        import_worker(self.join,self.inventory,self.coordinator_home)
        base=self.worker_home/'.config/grove/workers/pi-test'
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(base/'worker-cert.pem',base/'worker-key.pem')
        server.socket=context.wrap_socket(server.socket,server_side=True)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            with patch('cluster_client.Path.home',return_value=self.coordinator_home),patch.dict(os.environ,{},clear=True):
                cluster=Cluster(self.inventory,self.root/'coordinator')
                self.assertEqual(cluster.complete('installed-model','question','policy'),'TLS synthetic response')
        finally:
            server.shutdown();server.server_close();thread.join(timeout=2)


class WorkerBundle(unittest.TestCase):
    def test_archive_contains_only_selected_source_files_and_cannot_overwrite(self):
        with TemporaryDirectory() as folder:
            path=Path(folder)/'grove-worker.zip'
            bundle(path)
            with zipfile.ZipFile(path) as archive:
                self.assertEqual(set(archive.namelist()),set(WORKER_FILES))
                self.assertTrue(all((name.endswith('.py') or name == 'VERSION') and '/' not in name for name in archive.namelist()))
            with self.assertRaises(FileExistsError):bundle(path)


class GuidedSetup(unittest.TestCase):
    def test_cancel_does_not_start_setup(self):
        from cluster_setup import wizard
        with patch('builtins.input',side_effect=['worker','pi-test','pi-test.local','','','no']),patch('cluster_setup.setup_worker') as setup,patch('builtins.print'):
            wizard()
        setup.assert_not_called()

    def test_worker_prompts_produce_one_setup_call(self):
        from cluster_setup import wizard
        with patch('builtins.input',side_effect=['worker','pi-test','pi-test.local','local-model','local-image','yes']),patch('cluster_setup.setup_worker',return_value=Path('/private/join.json')) as setup,patch('builtins.print') as output:
            wizard()
        self.assertEqual(setup.call_args.args[:3],('pi-test','pi-test.local',8091))
        self.assertEqual(setup.call_args.args[4:],(['local-model'],'local-image'))
        self.assertFalse(any('token' in str(call).lower() for call in output.call_args_list))

    def test_ui_enrollment_uses_private_file_and_returns_only_public_result(self):
        from cluster_onboarding import enroll
        with TemporaryDirectory() as folder:
            root=Path(folder);plan={'tasks':[{'goal':'g','targets':['a.py']}]}
            (root/'improvement.json').write_text(json.dumps(plan))
            artifact=json.dumps(dict(version=1,id='pi-test',url='https://pi.test:8091',token='never-display',models=['local-model'],test_image_configured=True))
            with patch('cluster_setup.import_worker',return_value='pi-test') as imported,patch('cluster_setup.configure_plan') as configure:
                result=enroll(dict(enrollment=artifact,worker_model='local-model',use_tests=True),root,root/'home')
                self.assertEqual(result['worker'],'pi-test')
                self.assertNotIn('never-display',json.dumps(result))
                imported.assert_called_once();configure.assert_called_once()

    def test_ui_rejects_unadvertised_capability_before_enrollment(self):
        from cluster_onboarding import enroll
        artifact=json.dumps(dict(version=1,id='pi-test',models=[],test_image_configured=False))
        for options in (dict(worker_model='not-advertised'),dict(use_tests=True)):
            with patch('cluster_setup.import_worker') as imported:
                with self.assertRaises(ValueError):enroll(dict(enrollment=artifact,**options),Path('/unused'),Path('/unused'))
                imported.assert_not_called()


class PayloadClosure(unittest.TestCase):
    def test_top_level_imports_of_shipped_files_are_shipped(self):
        # A worker installed from the payload alone must import cleanly:
        # every top-level repo-local import of a shipped file has to ship.
        import ast
        from pathlib import Path as _P
        import cluster_setup
        root = _P(cluster_setup.__file__).resolve().parent
        local = {p.stem for p in root.glob('*.py')}
        shipped = set(cluster_setup.WORKER_FILES)

        def top_imports(name):
            try:
                tree = ast.parse((root/name).read_text(encoding='utf8'))
            except (OSError, SyntaxError):
                return set()
            found = set()
            for node in tree.body:
                if isinstance(node, ast.Import):
                    found.update(a.name.split('.')[0] for a in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    found.add(node.module.split('.')[0])
            return {m + '.py' for m in found if m in local}

        seen, stack = set(), [n for n in shipped if n.endswith('.py')]
        while stack:
            name = stack.pop()
            if name in seen:
                continue
            seen.add(name)
            stack.extend(top_imports(name) - seen)
        self.assertEqual(seen - shipped, set())
