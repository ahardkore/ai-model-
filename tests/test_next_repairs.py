"""Offline coverage for inference, database, scan and peripheral boundaries."""
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import sqlite3
import struct
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import database
import gguf_worker
import ollama88
from assistant import Assistant
from code_workspace import CodeWorkspace
from code_runner import run_tests
from memory import history
from reminder_time import normalize
from workspace import search


class NextRepairs(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)

    def test_ollama_response_cap_default_budget_and_incomplete_json(self):
        with patch('ollama88.HTTPConnection') as factory:
            response = factory.return_value.getresponse.return_value
            response.status = 200
            response.readline.return_value = b'{"message":{"content":"ok"},"done":true}\n'
            self.assertEqual(ollama88.complete('test', 'q', '', []), 'ok')
            payload = json.loads(factory.return_value.request.call_args.args[2])
            self.assertEqual(payload['options']['num_predict'], 512)
            response.readline.assert_called_with(ollama88.MAX_RESPONSE+1)
            response.readline.return_value = b'x'*(ollama88.MAX_RESPONSE+1)
            with self.assertRaisesRegex(ValueError, '1 MiB'):
                ollama88.complete('test', 'q', '', [])
            response.readline.return_value = b'{'
            with self.assertRaisesRegex(ValueError, 'Cannot read'):
                ollama88.complete('test', 'q', '', [])
            for budget in (0, -1, 4097):
                with self.assertRaises(ValueError):
                    ollama88.complete('test', 'q', '', [], max_tokens=budget)

    def test_database_works_without_windows_posix_permission_apis(self):
        class PortableOS:
            def __init__(self,hidden):self.hidden=hidden
            def __getattr__(self,name):
                if name in self.hidden:raise AttributeError(name)
                return getattr(os,name)
        for index,hidden in enumerate((('fchmod',),('O_NOFOLLOW',),('fchmod','O_NOFOLLOW'))):
            with self.subTest(hidden=hidden):
                path=self.root/('db-'+str(index))
                with patch.object(database,'os',PortableOS(hidden)):
                    with closing(database.connect(path)) as db, db:
                        db.execute('INSERT INTO turns(session,question,answer) VALUES (?,?,?)',('owner','q','a'))
                        self.assertEqual(db.execute('SELECT answer FROM turns').fetchone()[0],'a')
                        self.assertTrue(Path(str(path)+'-wal').exists())
                if os.name!='nt':
                    self.assertEqual(path.stat().st_mode & 0o777,0o600)

    @unittest.skipIf(os.name=='nt','POSIX symlink fixture')
    def test_database_preserves_primary_owner_links_and_refuses_sidecar_links(self):
        target=self.root/'owner.db';link=self.root/'assistant.db'
        link.symlink_to(target)
        with closing(database.connect(link)) as db:
            db.execute('CREATE TABLE owner(value TEXT)')
        self.assertTrue(link.is_symlink() and target.is_file())
        outside=self.root/'outside';outside.write_text('private')
        sidecar=self.root/'sidecar-wal';sidecar.symlink_to(outside)
        for nofollow in (True,False):
            class PortableOS:
                def __getattr__(self,name):
                    if name=='O_NOFOLLOW' and not nofollow:raise AttributeError(name)
                    return getattr(os,name)
            with self.subTest(nofollow=nofollow),patch.object(database,'os',PortableOS()):
                with self.assertRaises(OSError):database._private_open(sidecar,os.O_RDONLY,nofollow=True)
        self.assertEqual(outside.read_text(),'private')

    def test_ollama_total_deadline_interrupts_trickle_with_detached_socket(self):
        class Trickle(BaseHTTPRequestHandler):
            def do_POST(self):
                self.send_response(200)
                self.send_header('Content-Length', '1000')
                self.send_header('Connection', 'close')
                self.end_headers()
                try:
                    for _ in range(50):
                        self.wfile.write(b' ')
                        self.wfile.flush()
                        time.sleep(.02)
                except (BrokenPipeError, ConnectionResetError):
                    pass
            def log_message(self, *args):
                pass
        server = ThreadingHTTPServer(('127.0.0.1', 0), Trickle)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        actual = ollama88.HTTPConnection
        try:
            with patch('ollama88.REQUEST_TIMEOUT', .12), patch('ollama88.HTTPConnection', side_effect=lambda *a, **kw: actual('127.0.0.1', server.server_port, **kw)):
                started = time.monotonic()
                with self.assertRaises(ValueError):
                    ollama88.complete('test', 'q', '', [])
                self.assertLess(time.monotonic()-started, .8)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_scan_errors_are_visible_and_prevent_execution(self):
        (self.root/'blocked').mkdir()
        space = CodeWorkspace(str(self.root))
        self.addCleanup(space.close)
        actual = os.open
        def deny(name, *args, **kwargs):
            if name == 'blocked':
                raise PermissionError('denied')
            return actual(name, *args, **kwargs)
        with patch('code_workspace.os.open', side_effect=deny):
            listing = space.list_files()
            self.assertEqual(listing['errors'], ['blocked'])
            self.assertTrue(listing['limited'])
            with patch('code_runner.available', return_value=(True,'trusted:local')), patch('code_runner.subprocess.Popen') as start:
                with self.assertRaisesRegex(ValueError, 'scan incomplete'):
                    run_tests(space)
                start.assert_not_called()

    def test_migration_existing_history_fts_updates_deletes_and_isolation(self):
        path = self.root/'session.db'
        with closing(sqlite3.connect(path)) as db, db:
            db.execute('CREATE TABLE turns(id INTEGER PRIMARY KEY, session TEXT, question TEXT, answer TEXT)')
            db.execute("INSERT INTO turns VALUES (1,'a','solar battery','24 volts')")
        with closing(database.connect(path)) as db, db:
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], database.VERSION)
            self.assertEqual(db.execute('PRAGMA journal_mode').fetchone()[0], 'wal')
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='turns_fts'").fetchone():
                self.skipTest('SQLite has no FTS5')
            self.assertEqual(search(db, 'a', 'solar')[0][0], 1)
            self.assertEqual(search(db, 'b', 'solar'), [])
            db.execute("UPDATE turns SET question='lunar module' WHERE id=1")
            self.assertEqual(search(db, 'a', 'solar'), [])
            self.assertEqual(search(db, 'a', 'lunar')[0][0], 1)
            db.execute('DELETE FROM turns WHERE id=1')
            self.assertEqual(search(db, 'a', 'lunar'), [])
        # Reopening an up-to-date database never reruns schema initialization.
        with patch.object(database, 'SCHEMA', ['INVALID SQL']), closing(database.connect(path)):
            pass

    def test_fts_large_history_and_bounded_fallback(self):
        path = self.root/'large.db'
        with closing(database.connect(path)) as db, db:
            db.executemany('INSERT INTO turns(session,question,answer) VALUES (?,?,?)',
                           [('a','ancientneedle','old')]+[('a', f'recent {i}', 'reply') for i in range(1500)])
            fts = db.execute("SELECT 1 FROM sqlite_master WHERE name='turns_fts'").fetchone()
            if fts:
                self.assertEqual(search(db,'a','ancientneedle')[0][2], 'old')
                for name in ('insert', 'update', 'delete'):
                    db.execute('DROP TRIGGER turns_fts_'+name)
                db.execute('DROP TABLE turns_fts')
            self.assertEqual(search(db,'a','ancientneedle'), [])
            self.assertLessEqual(len(search(db,'a','recent',limit=4)), 4)

    def test_wal_read_during_write_and_bounded_busy_failure(self):
        path = self.root/'busy.db'
        history(path,'a',append=('old','answer'))
        with closing(database.connect(path)) as writer, closing(database.connect(path,timeout=.05)) as other:
            writer.execute('BEGIN IMMEDIATE')
            writer.execute("INSERT INTO turns(session,question,answer) VALUES ('a','pending','answer')")
            self.assertEqual(other.execute('SELECT count(*) FROM turns').fetchone()[0], 1)
            started = time.monotonic()
            with self.assertRaisesRegex(database.DatabaseBusy, 'retry'):
                other.execute("INSERT INTO turns(session,question,answer) VALUES ('b','q','a')")
            self.assertLess(time.monotonic()-started, .5)
            writer.rollback()

    def test_peripheral_timeout_errors_and_cleanup_escalation(self):
        import devices
        import peripheral_process
        import voice_service
        with patch('peripheral_process.subprocess.run', side_effect=subprocess.TimeoutExpired('device',1)):
            with self.assertRaisesRegex(ValueError,'espeak-ng'):
                devices.speak('test')
            with self.assertRaisesRegex(ValueError,'rpicam-still'):
                devices.capture(self.root/'image.jpg')
        process = Mock()
        process.poll.return_value = None
        process.wait.side_effect = [subprocess.TimeoutExpired('device',2), 0]
        with patch('voice_service.subprocess.Popen',return_value=process):
            with voice_service.microphone():
                pass
        process.terminate.assert_called_once()
        process.kill.assert_called_once()
        self.assertEqual([c.kwargs['timeout'] for c in process.wait.call_args_list], [2,2])
        process.stdout.close.assert_called_once()

    def test_reminders_enforce_explicit_device_local_policy(self):
        for value in ('2027-01-01T12:00Z','2027-01-01T12:00+02:00','not-a-date'):
            with self.assertRaises(ValueError):
                normalize(value)
        self.assertEqual(normalize('2027-01-01T12:00'), '2027-01-01 12:00')
        from tools import invoke
        with self.assertRaisesRegex(ValueError,'without a UTC offset'):
            invoke(self.root/'db', 'a', '/remind 2027-01-01 12:00+02:00 task', {})
        from workspace import project
        with self.assertRaisesRegex(ValueError,'without a UTC offset'):
            project(self.root/'db','a',dict(action='addTask',body='task',due='2027-01-01T12:00+02:00'))

    def fake_worker(self, behavior='normal', timeout=1):
        # Use a real separate process but a tiny fake engine, never a model or
        # llama_cpp in this offline suite. This exercises framing and teardown.
        script = self.root/'fake_gguf.py'
        script.write_text('''import sys,time
sys.path.insert(0,sys.argv[1])
from gguf_worker import serve
class Engine:
 def tokenize(self,b,**kw): return list(b)
 def detokenize(self,ids,**kw): return bytes(ids)
 def n_ctx(self): return 1024
 def create_chat_completion(self,**kw):
  if sys.argv[2]=='hang': time.sleep(30)
  if sys.argv[2]=='crash': sys.exit(9)
  return {'choices':[{'message':{'content':'ok'}}]}
serve(Engine(),sys.stdin.buffer,sys.stdout.buffer)
''')
        actual = subprocess.Popen
        def launch(*args,**kwargs):
            return actual([sys.executable,str(script),str(Path.cwd()),behavior],**kwargs)
        with patch('gguf_worker.subprocess.Popen',side_effect=launch):
            worker = gguf_worker.GGUFWorker('test.gguf',timeout=timeout)
        self.addCleanup(worker.close)
        return worker

    # GGUF is a 64-bit backend; the Pi Zero W profile refuses to load it. These
    # two tests cover the GGUF plumbing itself, so they pin the profile off and
    # stay meaningful when the suite is run on a Zero W.
    @patch.dict(os.environ, {'GROVE_PROFILE': 'off'})
    def test_gguf_rpc_and_no_native_load_in_dashboard(self):
        worker = self.fake_worker()
        self.assertEqual(worker.tokenize('café'.encode()), list('café'.encode()))
        self.assertEqual(worker.detokenize([65,66]), b'AB')
        self.assertEqual(worker.n_ctx(), 1024)
        self.assertEqual(worker.create_chat_completion(messages=[])['choices'][0]['message']['content'],'ok')
        with patch('assistant.GGUFWorker',return_value=worker):
            app=Assistant(dict(models={'test':'test.gguf'},profiles={}),self.root/'db')
            app.load_engine('test')
            self.assertIs(app.engine,worker)

    @patch.dict(os.environ, {'GROVE_PROFILE': 'off'})
    def test_gguf_timeout_crash_and_reload(self):
        for behavior in ('hang','crash'):
            worker = self.fake_worker(behavior,timeout=.1)
            with self.assertRaisesRegex(ValueError,'failed or timed out'):
                worker.create_chat_completion(messages=[])
            self.assertTrue(worker.closed)
            self.assertIsNotNone(worker.proc.poll())
            replacement = self.fake_worker()
            app=Assistant(dict(models={'test':'test.gguf'},profiles={}),self.root/'db')
            app.loaded, app.engine = 'test', worker
            with patch('assistant.GGUFWorker',return_value=replacement):
                app.load_engine('test')
            self.assertIs(app.engine,replacement)

    def test_gguf_cancellation_terminates_pending_call(self):
        worker = self.fake_worker('hang')
        errors=[]
        def request():
            try:
                worker.create_chat_completion(messages=[])
            except ValueError as error:
                errors.append(str(error))
        thread = threading.Thread(target=request)
        thread.start()
        time.sleep(.05)
        worker.cancel()
        thread.join(timeout=3)
        self.assertFalse(thread.is_alive())
        self.assertTrue(errors)
        self.assertIsNotNone(worker.proc.poll())
