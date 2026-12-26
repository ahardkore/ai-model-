"""Regression tests for resource limits and dashboard access boundaries."""
import base64
import fcntl
import json
import os
import socket
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread, Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile

import books
import cpu_policy
import book_jobs
import dashboard
from book_jobs import BookJobs
from worker import Worker
from studio import Studio


class CpuPolicy(unittest.TestCase):
    def test_thread_defaults_and_explicit_overrides(self):
        with patch.dict(os.environ, {'OMP_NUM_THREADS': '3'}, clear=True):
            cpu_policy.configure_cpu_threads()
            self.assertEqual(os.environ['OMP_NUM_THREADS'], '3')
            self.assertEqual(os.environ['OPENBLAS_NUM_THREADS'], '1')
            self.assertEqual(os.environ['MKL_NUM_THREADS'], '1')
            self.assertEqual(os.environ['NUMEXPR_NUM_THREADS'], '1')

    def test_background_priority_override_and_invalid_value(self):
        with patch('cpu_policy.os.nice') as nice, patch.dict(os.environ, {}, clear=True):
            cpu_policy.lower_background_priority()
            nice.assert_called_with(10)
            os.environ['GROVE_BACKGROUND_NICE'] = '3'
            cpu_policy.lower_background_priority()
            nice.assert_called_with(3)
            os.environ['GROVE_BACKGROUND_NICE'] = '0'
            nice.reset_mock()
            cpu_policy.lower_background_priority()
            nice.assert_not_called()
            os.environ['GROVE_BACKGROUND_NICE'] = 'invalid'
            cpu_policy.lower_background_priority()
            nice.assert_called_with(10)


class ArchiveLimits(unittest.TestCase):
    def test_epub_compressed_member_limit(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'bomb.epub'
            with ZipFile(path, 'w', ZIP_DEFLATED) as archive:
                archive.writestr('META-INF/container.xml', '<container><rootfile full-path="book.opf"/></container>')
                archive.writestr('book.opf', '<package><manifest><item id="x" href="x.html"/></manifest><spine><itemref idref="x"/></spine></package>')
                archive.writestr('x.html', '<p>' + 'a' * 20000 + '</p>')
            with self.assertRaisesRegex(ValueError, 'archive size limit'):
                list(books.sections(path, path.name, archive_limit=1000))

    def test_docx_member_limit(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'bomb.docx'
            with ZipFile(path, 'w', ZIP_DEFLATED) as archive:
                archive.writestr('word/document.xml', '<root>' + 'a' * 20000 + '</root>')
            with self.assertRaisesRegex(ValueError, 'archive size limit'):
                list(books.sections(path, path.name, archive_limit=1000))

    def test_pdf_page_limit(self):
        from pypdf import PdfWriter
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'large.pdf'
            writer = PdfWriter()
            writer.add_blank_page(width=100, height=100)
            writer.add_blank_page(width=100, height=100)
            writer.write(path)
            with patch.dict('os.environ', {'GROVE_PDF_PAGE_LIMIT': '1'}):
                with self.assertRaisesRegex(ValueError, '1-page'):
                    list(books.sections(path, path.name))


class ImportJobs(unittest.TestCase):
    def test_real_comparison_and_library_training_jobs(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            studio = Studio(root / 'studio', dict(models={}, profiles={}))
            studio.action(dict(action='train', steps=2, width=8, heads=2, context=4,
                               layers=1, merges=0, content='abcabc'))
            self.assertEqual(studio.job.wait(timeout=20), 0)
            studio.status()
            second = root / 'second.npz'
            shutil.copyfile(studio.output, second)
            jobs = BookJobs(timeout=30, root=root / 'analysis-jobs')
            upload = TemporaryDirectory()
            (Path(upload.name) / 'upload').write_text('abcabc')
            token = jobs.start_comparison('a', upload, [studio.output, second])
            def wait(token):
                deadline = time.monotonic() + 30
                while True:
                    result = jobs.get(token, 'a')
                    if result['state'] == 'done' and not jobs._running(jobs.root / token):
                        return result
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(0.05)
            result = wait(token)
            self.assertEqual(len(result.get('scores', [])), 2, result)
            self.assertFalse((jobs.root / token / 'upload').exists())
            book = root / 'sample.txt'
            book.write_text('Mira built Solis in 2018. Solis is located in Bergen.')
            db = root / 'books.db'
            books.learn(db, 'a', book)
            token = jobs.start_embeddings('a', TemporaryDirectory(), db)
            result = wait(token)
            self.assertIn('terms', result.get('message', ''), result)
            with sqlite3.connect(db) as conn:
                self.assertGreater(conn.execute('SELECT count(*) FROM book_vectors WHERE session=?', ('a',)).fetchone()[0], 0)
                self.assertEqual(conn.execute('SELECT count(*) FROM book_vectors WHERE session=?', ('b',)).fetchone()[0], 0)

    def test_analysis_slot_shared_by_comparison_and_library_training(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            script = root / 'worker.py'
            script.write_text('import time\ntime.sleep(30)\n')
            jobs = BookJobs(root=root / 'jobs', timeout=10)
            with patch.object(book_jobs, 'ANALYSIS_WORKER', script):
                token = jobs.start_embeddings('a', TemporaryDirectory(), root / 'db')
                upload = TemporaryDirectory()
                try:
                    (Path(upload.name) / 'upload').write_text('text')
                    with self.assertRaisesRegex(ValueError, 'already running'):
                        jobs.start_comparison('a', upload, [root / 'a.npz', root / 'b.npz'])
                finally:
                    upload.cleanup()
                jobs.get(token, 'a', cancel=True)
                deadline = time.monotonic() + 5
                while jobs.get(token, 'a')['state'] != 'done':
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(0.05)

    def test_cancelled_library_job_does_not_publish_partial_vectors(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            db = root / 'books.db'
            book = root / 'sample.txt'
            book.write_text('Mira built Solis. Solis is in Bergen.')
            books.learn(db, 'a', book)
            # A competing writer forces the job to wait before it can begin its
            # transaction. Cancellation must not change the existing library.
            with sqlite3.connect(db) as lock:
                lock.execute('BEGIN IMMEDIATE')
                jobs = BookJobs(timeout=10, root=root / 'jobs')
                token = jobs.start_embeddings('a', TemporaryDirectory(), db)
                time.sleep(0.3)
                jobs.get(token, 'a', cancel=True)
                deadline = time.monotonic() + 6
                while jobs.get(token, 'a')['state'] != 'done':
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(0.05)
                self.assertIn('cancelled', jobs.get(token, 'a')['error'])
                self.assertEqual(lock.execute('SELECT count(*) FROM books WHERE session=?', ('a',)).fetchone()[0], 1)
            with sqlite3.connect(db) as conn:
                self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name='book_vectors'").fetchone())

    def test_document_index_job_publishes_and_preserves_other_documents(self):
        from knowledge import rebuild, search
        with TemporaryDirectory() as folder:
            root = Path(folder)
            docs = root / 'documents'
            docs.mkdir()
            (docs / 'old.txt').write_text('The battery lasts five hours.')
            db = root / 'documents.db'
            rebuild(docs, db)
            jobs = BookJobs(root=root / 'jobs', timeout=15)
            upload = TemporaryDirectory()
            (Path(upload.name) / 'upload').write_text('A cedar grows beside the river.')
            token = jobs.start_index('a', upload, root, db, 'new.txt', False)
            deadline = time.monotonic() + 15
            while True:
                result = jobs.get(token, 'a')
                if result['state'] == 'done':
                    break
                self.assertLess(time.monotonic(), deadline)
                time.sleep(0.05)
            self.assertIn('indexed', result.get('message', ''), result)
            self.assertIn('battery', search(db, 'battery')[0][1])
            self.assertIn('cedar', search(db, 'cedar')[0][1])
            self.assertEqual((docs / 'new.txt').read_text(), 'A cedar grows beside the river.')
            self.assertFalse((jobs.root / token / 'staging').exists())

    def test_document_index_cancellation_keeps_old_index(self):
        from knowledge import rebuild, search
        with TemporaryDirectory() as folder:
            root = Path(folder)
            docs = root / 'documents'
            docs.mkdir()
            (docs / 'old.txt').write_text('The battery lasts five hours.')
            db = root / 'documents.db'
            rebuild(docs, db)
            # Run the real worker with a controlled slow rebuild in its import path.
            worker = root / 'index_job_worker.py'
            shutil.copyfile(Path(__file__).with_name('index_job_worker.py'), worker)
            (root / 'knowledge.py').write_text("from pathlib import Path\nimport time\ndef rebuild(folder, database, semantic):\n (Path(folder).parent/'ready').write_text('ready')\n time.sleep(30)\n")
            jobs = BookJobs(root=root / 'jobs', timeout=15)
            upload = TemporaryDirectory()
            (Path(upload.name) / 'upload').write_text('replacement')
            pythonpath = str(Path(cpu_policy.__file__).resolve().parent) + os.pathsep + os.environ.get('PYTHONPATH', '')
            with patch.object(book_jobs, 'INDEX_WORKER', worker), patch.dict(os.environ, {'PYTHONPATH': pythonpath}):
                token = jobs.start_index('a', upload, root, db, 'old.txt', False)
            deadline = time.monotonic() + 8
            while not (jobs.root / token / 'staging' / 'ready').exists():
                self.assertLess(time.monotonic(), deadline)
                time.sleep(0.05)
            jobs.get(token, 'a', cancel=True)
            while jobs.get(token, 'a')['state'] != 'done':
                self.assertLess(time.monotonic(), deadline)
                time.sleep(0.05)
            self.assertIn('interrupted', jobs.get(token, 'a')['error'])
            self.assertEqual((docs / 'old.txt').read_text(), 'The battery lasts five hours.')
            self.assertIn('battery', search(db, 'battery')[0][1])
            self.assertFalse((jobs.root / token / 'staging').exists())

    def test_document_publication_journal_recovers_both_rename_boundaries(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            jobs_root = root / 'jobs'
            jobs_root.mkdir()
            doc = root / 'document.txt'
            doc.write_text('old')
            # Index already published: recovery must finish the document rename.
            job = jobs_root / ('A' * 32)
            staged = job / 'staging' / 'documents'
            staged.mkdir(parents=True)
            (staged / 'document.txt').write_text('new')
            (job / 'publication.json').write_text(json.dumps({'name': 'document.txt', 'document': str(doc)}))
            BookJobs(root=jobs_root)
            self.assertEqual(doc.read_text(), 'new')
            self.assertFalse((job / 'publication.json').exists())
            # Index not yet published: recovery must leave the old doc intact.
            staged.mkdir(parents=True)
            (staged / 'document.txt').write_text('not published')
            (job / 'staging' / 'index.db').write_bytes(b'pending')
            (job / 'publication.json').write_text(json.dumps({'name': 'document.txt', 'document': str(doc)}))
            BookJobs(root=jobs_root)
            self.assertEqual(doc.read_text(), 'new')
            self.assertFalse((job / 'staging').exists())

    def test_pending_document_publication_retries_after_error(self):
        import index_publication
        with TemporaryDirectory() as folder:
            root = Path(folder)
            jobs_root = root / 'jobs'
            jobs_root.mkdir()
            doc = root / 'document.txt'
            doc.write_text('old')
            job = jobs_root / ('B' * 32)
            staged = job / 'staging' / 'documents'
            staged.mkdir(parents=True)
            (staged / 'document.txt').write_text('new')
            (job / 'metadata.json').write_text(json.dumps(dict(session='a', label='Document indexing')))
            (job / 'publication.json').write_text(json.dumps({'name': 'document.txt', 'document': str(doc)}))
            (job / 'result.json').write_text(json.dumps({'error': 'Document publication pending; check permissions'}))
            original = os.replace
            def fail_document(src, dst):
                if Path(dst) == doc:
                    raise PermissionError('simulated')
                return original(src, dst)
            with patch.object(index_publication.os, 'replace', side_effect=fail_document):
                manager = BookJobs(root=jobs_root)
                self.assertIn('pending', manager.get(job.name, 'a')['error'])
                self.assertTrue((job / 'publication.json').exists())
                self.assertEqual(doc.read_text(), 'old')
            self.assertIn('recovered', manager.get(job.name, 'a')['message'])
            self.assertEqual(doc.read_text(), 'new')
            self.assertFalse((job / 'staging').exists())

    def test_real_evaluation_job(self):
        with TemporaryDirectory() as root:
            studio = Studio(root, dict(models={}, profiles={}))
            studio.action(dict(action='train', steps=2, width=8, heads=2, context=4,
                               layers=1, merges=0, content='abcabc'))
            self.assertEqual(studio.job.wait(timeout=20), 0)
            studio.status()
            suite = Path(root) / 'suite.jsonl'
            suite.write_text(json.dumps(dict(prompt='a', accept=['a'], category='test')) + '\n')
            folder = TemporaryDirectory()
            jobs = BookJobs(timeout=30, root=Path(root) / 'eval-jobs')
            token = jobs.start_evaluation('a', folder, studio.output, suite)
            deadline = time.monotonic() + 30
            while True:
                result = jobs.get(token, 'a')
                if result['state'] == 'done':
                    break
                self.assertLess(time.monotonic(), deadline)
                time.sleep(0.05)
            self.assertIn('report', result, result)
            self.assertEqual(result['report']['total'], 1)
            with self.assertRaisesRegex(ValueError, 'Unknown job'):
                jobs.get(token, 'other')

    def test_job_survives_manager_restart_and_can_be_cancelled(self):
        with TemporaryDirectory() as root:
            root = Path(root)
            script = root / 'worker.py'
            script.write_text('import time\ntime.sleep(30)\n')
            folder = TemporaryDirectory()
            (Path(folder.name) / 'upload').write_bytes(b'test')
            path = root / 'jobs'
            first = BookJobs(timeout=10, root=path)
            with patch.object(book_jobs, 'BOOK_WORKER', script):
                token = first.start(root / 'db', 'session-a', folder, 'test.txt', False)
            second = BookJobs(timeout=10, root=path)
            self.assertEqual(second.get(token, 'session-a')['state'], 'running')
            with self.assertRaisesRegex(ValueError, 'Unknown job'):
                second.get(token, 'session-b')
            second.get(token, 'session-a', cancel=True)
            deadline = time.monotonic() + 5
            while second.get(token, 'session-a')['state'] != 'done':
                self.assertLess(time.monotonic(), deadline)
                time.sleep(0.05)
            result = BookJobs(root=path).get(token, 'session-a')
            self.assertIn('interrupted', result['error'])
            self.assertFalse((path / token / 'upload').exists())

    def test_supervisor_survives_parent_process_exit(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            script = root / 'worker.py'
            script.write_text("import json,sys,time\ntime.sleep(.3)\nopen(sys.argv[-1],'w').write(json.dumps({'message':'finished'}))\n")
            launcher = root / 'launch.py'
            launcher.write_text("import sys,tempfile,pathlib\nsys.path.insert(0,sys.argv[3])\nimport book_jobs\nbook_jobs.BOOK_WORKER=pathlib.Path(sys.argv[2])\nf=tempfile.TemporaryDirectory()\n(pathlib.Path(f.name)/'upload').write_text('sample')\nj=book_jobs.BookJobs(root=sys.argv[1],timeout=5)\nprint(j.start('db','a',f,'x.txt',False),flush=True)\n")
            token = subprocess.check_output([sys.executable, str(launcher), str(root / 'jobs'), str(script), str(Path(book_jobs.__file__).resolve().parent)], text=True).strip()
            jobs = BookJobs(root=root / 'jobs')
            deadline = time.monotonic() + 8
            while jobs.get(token, 'a')['state'] != 'done':
                self.assertLess(time.monotonic(), deadline)
                time.sleep(0.05)
            self.assertEqual(jobs.get(token, 'a').get('message'), 'finished')

    def test_worker_does_not_outlive_killed_supervisor(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            script = root / 'worker.py'
            script.write_text("import os,sys,time\nfrom pathlib import Path\np=Path(sys.argv[-1]).parent\n(p/'ready').write_text(str(os.getppid()))\ntime.sleep(2)\n(p/'survived').write_text('bad')\n")
            upload = TemporaryDirectory()
            (Path(upload.name) / 'upload').write_text('sample')
            jobs = BookJobs(root=root / 'jobs', timeout=10)
            with patch.object(book_jobs, 'BOOK_WORKER', script):
                token = jobs.start(root / 'db', 'a', upload, 'test.txt', False)
            job = jobs.root / token
            deadline = time.monotonic() + 5
            while not (job / 'ready').exists():
                self.assertLess(time.monotonic(), deadline)
                time.sleep(0.05)
            os.kill(int((job / 'ready').read_text()), signal.SIGKILL)
            while jobs.get(token, 'a')['state'] != 'done':
                self.assertLess(time.monotonic(), deadline)
                time.sleep(0.05)
            self.assertIn('interrupted', jobs.get(token, 'a')['error'])
            time.sleep(2.1)
            self.assertFalse((job / 'survived').exists())

    def test_watchdog_survives_manager_restart(self):
        with TemporaryDirectory() as root:
            root = Path(root)
            script = root / 'worker.py'
            script.write_text('import time\ntime.sleep(30)\n')
            folder = TemporaryDirectory()
            (Path(folder.name) / 'upload').write_bytes(b'test')
            first = BookJobs(timeout=0.2, root=root / 'jobs')
            with patch.object(book_jobs, 'BOOK_WORKER', script):
                token = first.start(root / 'db', 'a', folder, 'test.txt', False)
            second = BookJobs(root=root / 'jobs')
            deadline = time.monotonic() + 5
            while second.get(token, 'a')['state'] != 'done':
                self.assertLess(time.monotonic(), deadline)
                time.sleep(0.05)
            self.assertIn('time limit', second.get(token, 'a')['error'])

    def test_completed_jobs_are_pruned_at_capacity(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            script = root / 'worker.py'
            script.write_text("import json,sys\nopen(sys.argv[-1],'w').write(json.dumps({'message':'ok'}))\n")
            jobs = BookJobs(root=root / 'jobs', capacity=1, timeout=5)
            def run():
                upload = TemporaryDirectory()
                (Path(upload.name) / 'upload').write_text('x')
                with patch.object(book_jobs, 'BOOK_WORKER', script):
                    token = jobs.start(root / 'db', 'a', upload, 'x.txt', False)
                deadline = time.monotonic() + 5
                while jobs.get(token, 'a')['state'] != 'done':
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(0.05)
                # The result can appear just before the supervisor releases its lock.
                while jobs._running(jobs.root / token):
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(0.01)
                return token
            first = run()
            second = run()
            self.assertNotEqual(first, second)
            self.assertEqual(jobs.root.stat().st_mode & 0o777, 0o700)
            with self.assertRaisesRegex(ValueError, 'Unknown job'):
                jobs.get(first, 'a')
            self.assertEqual(jobs.get(second, 'a')['message'], 'ok')

    def test_abandoned_job_reports_interrupted(self):
        with TemporaryDirectory() as root:
            jobs = BookJobs(root=root)
            token = 'A' * 32
            job = Path(root) / token
            job.mkdir()
            (job / 'metadata.json').write_text(json.dumps(dict(session='a', label='Import')))
            (job / 'upload').write_text('private')
            self.assertIn('interrupted', jobs.get(token, 'a')['error'])
            self.assertFalse((job / 'upload').exists())
            with self.assertRaises(ValueError):
                jobs.get('../' + token, 'a')

    def test_cancel_and_capacity(self):
        with TemporaryDirectory() as root:
            script = Path(root) / 'book_job_worker.py'
            script.write_text('import time\ntime.sleep(30)\n')
            folder = TemporaryDirectory()
            (Path(folder.name) / 'upload').write_bytes(b'test')
            jobs = BookJobs(timeout=10, root=Path(root) / 'book-jobs')
            with patch.object(book_jobs, 'BOOK_WORKER', script):
                token = jobs.start('db', 'a', folder, 'x.txt', False)
                other = TemporaryDirectory()
                try:
                    with self.assertRaisesRegex(ValueError, 'already running'):
                        jobs.start('db', 'a', other, 'x.txt', False)
                finally:
                    other.cleanup()
                jobs.get(token, 'a', cancel=True)
                deadline = time.monotonic() + 5
                while jobs.get(token, 'a')['state'] != 'done':
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(0.02)
                self.assertIn('interrupted', jobs.get(token, 'a')['error'])



class DashboardAccess(unittest.TestCase):
    def setUp(self):
        # These exercise the desktop dashboard API. The Pi Zero W profile
        # deliberately refuses training, indexing and evaluation, so pin it off
        # to keep the assertions about the API itself valid on any machine.
        profile = patch.dict(os.environ, {'GROVE_PROFILE': 'off'})
        profile.start()
        self.addCleanup(profile.stop)
        self.server = dashboard.BoundedHTTPServer(('127.0.0.1', 0), dashboard.Handler)
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.thread.join)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, headers):
        connection = HTTPConnection('127.0.0.1', self.server.server_port, timeout=3)
        self.addCleanup(connection.close)
        connection.request('GET', '/missing', headers=headers)
        result = connection.getresponse()
        result.read()
        return result.status

    def test_preview_requires_credentials_and_checks_origin(self):
        with patch.object(dashboard, 'args', SimpleNamespace(preview=True), create=True), \
             patch.object(dashboard, 'preview_token', 'secret', create=True):
            self.assertEqual(self.request({'Host': 'example.test'}), 401)
            credential = base64.b64encode(b'grove:secret').decode()
            headers = {'Host': 'example.test', 'Authorization': 'Basic ' + credential}
            self.assertEqual(self.request(headers), 404)
            self.assertEqual(self.request(dict(headers, Origin='https://evil.test')), 403)
            self.assertEqual(self.request(dict(headers, Origin='https://example.test')), 404)

    def test_project_api_requires_header_and_isolates_sessions(self):
        with TemporaryDirectory() as folder, \
             patch.object(dashboard, 'args', SimpleNamespace(preview=False), create=True), \
             patch.object(dashboard, 'bot', SimpleNamespace(db=str(Path(folder) / 'chat.db')), create=True):
            connection = HTTPConnection('127.0.0.1', self.server.server_port, timeout=3)
            self.addCleanup(connection.close)
            headers = {'Host': '127.0.0.1:8080', 'Content-Type': 'application/json'}
            body = json.dumps(dict(action='saveEntry', session='a', table='notes', title='key', body='secret'))
            connection.request('POST', '/api', body, headers)
            response = connection.getresponse()
            self.assertEqual(response.status, 403)
            response.read()
            headers['X-Pi'] = '1'
            connection.request('POST', '/api', body, headers)
            response = connection.getresponse()
            self.assertEqual(response.status, 200)
            response.read()
            connection.request('POST', '/api', json.dumps(dict(action='project', session='b')), headers)
            response = connection.getresponse()
            self.assertEqual(response.status, 200)
            self.assertEqual(json.loads(response.read())['entries']['notes'], [])

    def test_slow_upload_does_not_block_other_requests(self):
        with patch.object(dashboard, 'args', SimpleNamespace(preview=False), create=True):
            with socket.create_connection(('127.0.0.1', self.server.server_port), timeout=3) as sock:
                sock.sendall(b'POST /book HTTP/1.1\r\nHost: 127.0.0.1:8080\r\nX-Pi: 1\r\nX-Session: a\r\nX-Book: a.txt\r\nContent-Length: 100\r\n\r\na')
                # A second request must complete while the body is still incomplete.
                self.assertEqual(self.request({'Host': '127.0.0.1:8080'}), 404)

    def test_slow_body_has_total_deadline(self):
        with patch.object(dashboard, 'args', SimpleNamespace(preview=False), create=True), \
             patch.object(dashboard, 'BODY_TIMEOUT', 0.2):
            with socket.create_connection(('127.0.0.1', self.server.server_port), timeout=3) as sock:
                sock.sendall(b'POST /api HTTP/1.1\r\nHost: 127.0.0.1:8080\r\nX-Pi: 1\r\nContent-Length: 100\r\n\r\n{')
                time.sleep(0.3)
                self.assertIn(b'400', sock.recv(4096))
            # A subsequent connection is not stuck behind the abandoned upload.
            self.assertEqual(self.request({'Host': '127.0.0.1:8080'}), 404)

    def test_analysis_api_validates_models_and_polls(self):
        with TemporaryDirectory() as folder, \
             patch.object(dashboard, 'args', SimpleNamespace(preview=False), create=True), \
             patch.object(dashboard, 'studio', SimpleNamespace(root=Path(folder), status=lambda: {'versions': ['Run-1', 'Run-2']}), create=True), \
             patch.object(dashboard, 'analysis_jobs') as jobs:
            jobs.start_comparison.return_value = 'token'
            jobs.get.return_value = {'state': 'running'}
            conn = HTTPConnection('127.0.0.1', self.server.server_port, timeout=3)
            self.addCleanup(conn.close)
            headers = {'Host': '127.0.0.1:8080', 'X-Pi': '1'}
            req = dict(action='compare', session='a', names=['Run-1', '../secret'], reference='abc')
            conn.request('POST', '/api', json.dumps(req), headers)
            response = conn.getresponse()
            self.assertEqual(response.status, 400)
            response.read()
            req['names'] = ['Run-1', 'Run-2']
            conn.request('POST', '/api', json.dumps(req), headers)
            response = conn.getresponse()
            self.assertEqual(response.status, 202)
            self.assertEqual(json.loads(response.read())['job'], 'token')
            conn.request('POST', '/api', json.dumps(dict(action='cancelAnalysisJob', session='a', job='token')), headers)
            response = conn.getresponse()
            self.assertEqual(json.loads(response.read())['state'], 'running')
            jobs.get.assert_called_with('token', 'a', cancel=True)
            jobs.start_comparison.call_args.args[1].cleanup()

    def test_library_training_api_is_asynchronous(self):
        with TemporaryDirectory() as folder, \
             patch.object(dashboard, 'args', SimpleNamespace(preview=False), create=True), \
             patch.object(dashboard, 'bot', SimpleNamespace(db=str(Path(folder) / 'books.db')), create=True), \
             patch.object(dashboard, 'analysis_jobs') as jobs:
            jobs.start_embeddings.return_value = 'token'
            conn = HTTPConnection('127.0.0.1', self.server.server_port, timeout=3)
            self.addCleanup(conn.close)
            headers = {'Host': '127.0.0.1:8080', 'X-Pi': '1'}
            conn.request('POST', '/api', json.dumps(dict(action='embedLibrary', session='a')), headers)
            response = conn.getresponse()
            self.assertEqual(response.status, 202)
            self.assertEqual(json.loads(response.read())['job'], 'token')
            self.assertEqual(jobs.start_embeddings.call_args.args[0], 'a')
            jobs.start_embeddings.call_args.args[1].cleanup()

    def test_document_index_api_validates_and_starts_job(self):
        with TemporaryDirectory() as folder, \
             patch.object(dashboard, 'args', SimpleNamespace(preview=False), create=True), \
             patch.object(dashboard, 'cfg', {'studio_index': str(Path(folder) / 'docs.db')}, create=True), \
             patch.object(dashboard, 'studio', SimpleNamespace(root=Path(folder)), create=True), \
             patch.object(dashboard, 'analysis_jobs') as jobs:
            jobs.start_index.return_value = 'token'
            conn = HTTPConnection('127.0.0.1', self.server.server_port, timeout=3)
            self.addCleanup(conn.close)
            headers = {'Host': '127.0.0.1:8080', 'X-Pi': '1'}
            req = dict(action='index', session='a', name='bad.exe', content='hello')
            conn.request('POST', '/api', json.dumps(req), headers)
            response = conn.getresponse()
            self.assertEqual(response.status, 400)
            response.read()
            req['name'] = '../../guide.txt'
            conn.request('POST', '/api', json.dumps(req), headers)
            response = conn.getresponse()
            self.assertEqual(response.status, 202)
            self.assertEqual(json.loads(response.read())['job'], 'token')
            self.assertEqual(jobs.start_index.call_args.args[4], 'guide.txt')
            jobs.start_index.call_args.args[1].cleanup()

    def test_evaluation_api_starts_and_polls_job(self):
        with TemporaryDirectory() as folder, \
             patch.object(dashboard, 'args', SimpleNamespace(preview=False), create=True), \
             patch.object(dashboard, 'studio', SimpleNamespace(root=Path(folder), status=lambda: {'versions': ['Run-1']}), create=True), \
             patch.object(dashboard, 'evaluation_jobs') as jobs:
            jobs.start_evaluation.return_value = 'opaque-token'
            jobs.get.return_value = {'state': 'running'}
            conn = HTTPConnection('127.0.0.1', self.server.server_port, timeout=3)
            self.addCleanup(conn.close)
            headers = {'Host': '127.0.0.1:8080', 'X-Pi': '1'}
            conn.request('POST', '/api', json.dumps(dict(action='evaluate', session='a', version='Run-1')), headers)
            response = conn.getresponse()
            self.assertEqual(response.status, 202)
            self.assertEqual(json.loads(response.read())['job'], 'opaque-token')
            conn.request('POST', '/api', json.dumps(dict(action='evaluationJob', session='a', job='opaque-token')), headers)
            response = conn.getresponse()
            self.assertEqual(json.loads(response.read())['state'], 'running')
            jobs.get.assert_called_with('opaque-token', 'a', cancel=False)
            # The fake manager did not take ownership of its temporary folder.
            jobs.start_evaluation.call_args.args[1].cleanup()

    def test_status_and_job_poll_remain_responsive_during_inference(self):
        entered, release = Event(), Event()
        class SlowBot:
            db = 'unused'
            engine = None
            loaded = None
            token_probability = None
            def ask(self, *args):
                entered.set()
                if not release.wait(10):
                    raise RuntimeError('test timeout')
                return 'Local', 'done'
        result = []
        def request_ask():
            conn = HTTPConnection('127.0.0.1', self.server.server_port, timeout=8)
            try:
                body = json.dumps(dict(action='ask', session='a', text='hello', model='Local tools', profile='Default'))
                conn.request('POST', '/api', body, {'Host': '127.0.0.1:8080', 'X-Pi': '1'})
                response = conn.getresponse()
                result.append((response.status, json.loads(response.read())))
            finally:
                conn.close()
        config = dict(models={}, profiles={'Default': ''})
        model_root = TemporaryDirectory()
        self.addCleanup(model_root.cleanup)
        studio = SimpleNamespace(status=lambda: {}, root=Path(model_root.name))
        manager = SimpleNamespace(get=lambda *args, **kwargs: {'state': 'running'})
        with patch.object(dashboard, 'args', SimpleNamespace(preview=False), create=True), \
             patch.object(dashboard, 'bot', SlowBot(), create=True), \
             patch.object(dashboard, 'cfg', config, create=True), \
             patch.object(dashboard, 'studio', studio, create=True), \
             patch.object(dashboard, 'timings', [], create=True), \
             patch.object(dashboard, 'history', return_value=[]), \
             patch('memory.history_page', return_value=dict(turns=[],before=None,has_more=False)), \
             patch.object(dashboard, 'due_reminders', return_value=[]), \
             patch.object(dashboard, 'analysis_jobs', manager), \
             patch.object(dashboard, 'status', return_value={}):
            thread = Thread(target=request_ask)
            thread.start()
            try:
                self.assertTrue(entered.wait(3))
                start = time.monotonic()
                self.assertEqual(self.request({'Host': '127.0.0.1:8080'}), 404)
                conn = HTTPConnection('127.0.0.1', self.server.server_port, timeout=3)
                self.addCleanup(conn.close)
                headers = {'Host': '127.0.0.1:8080', 'X-Pi': '1'}
                conn.request('GET', '/status', headers=headers)
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                response.read()
                conn.request('POST', '/api', json.dumps(dict(action='analysisJob', session='a', job='x')), headers)
                response = conn.getresponse()
                self.assertEqual(json.loads(response.read())['state'], 'running')
                conn.request('POST', '/api', json.dumps(dict(action='due', session='a')), headers)
                response = conn.getresponse()
                self.assertEqual(json.loads(response.read())['due'], [])
                conn.request('POST', '/api', json.dumps(dict(action='ask', session='a', text='Hello', model='Local tools', profile='Default')), headers)
                response = conn.getresponse()
                self.assertEqual(response.status, 503)
                self.assertIn('busy', json.loads(response.read())['error'])
                self.assertLess(time.monotonic() - start, 3)
            finally:
                release.set()
                thread.join(timeout=5)
            self.assertFalse(thread.is_alive())
            self.assertEqual(result[0][0], 200)
            self.assertEqual(result[0][1]['route'], 'Local')

    def test_slow_download_does_not_block_status_or_stop(self):
        entered, release = Event(), Event()
        calls, result = [], []
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'Run-1.npz').write_bytes(b'model')
            studio = SimpleNamespace(root=root, status=lambda: {'versions': ['Run-1']},
                                     action=lambda req: calls.append(req['action']))
            def slow_copy(src, dst):
                entered.set()
                if not release.wait(6):
                    raise RuntimeError('test download timed out')
                dst.write(src.read())
            def download():
                conn = HTTPConnection('127.0.0.1', self.server.server_port, timeout=8)
                try:
                    conn.request('GET', '/export/Run-1', headers={'Host': '127.0.0.1:8080'})
                    response = conn.getresponse()
                    result.append((response.status, response.read()))
                finally:
                    conn.close()
            with patch.object(dashboard, 'args', SimpleNamespace(preview=False), create=True), \
                 patch.object(dashboard, 'cfg', dict(models={}, profiles={}), create=True), \
                 patch.object(dashboard, 'studio', studio, create=True), \
                 patch.object(dashboard, 'status', return_value={}), \
                 patch.object(shutil, 'copyfileobj', side_effect=slow_copy):
                thread = Thread(target=download)
                thread.start()
                try:
                    self.assertTrue(entered.wait(3))
                    conn = HTTPConnection('127.0.0.1', self.server.server_port, timeout=2)
                    self.addCleanup(conn.close)
                    headers = {'Host': '127.0.0.1:8080', 'X-Pi': '1'}
                    conn.request('GET', '/status', headers=headers)
                    response = conn.getresponse()
                    self.assertEqual(response.status, 200)
                    response.read()
                    conn.request('POST', '/api', json.dumps({'action': 'stop', 'session': 'a'}), headers)
                    response = conn.getresponse()
                    self.assertEqual(response.status, 200)
                    response.read()
                    self.assertEqual(calls, ['stop'])
                finally:
                    release.set()
                    thread.join(timeout=5)
                self.assertFalse(thread.is_alive())
                self.assertEqual(result, [(200, b'model')])

    def test_total_header_deadline(self):
        with patch.object(dashboard, 'HEADER_TIMEOUT', 0.2), \
             patch.object(dashboard, 'args', SimpleNamespace(preview=False), create=True):
            with socket.create_connection(('127.0.0.1', self.server.server_port), timeout=3) as sock:
                sock.sendall(b'GET /missing HTTP/1.1\r\nHost:')
                time.sleep(0.3)
                self.assertEqual(sock.recv(100), b'')
            self.assertEqual(self.request({'Host': '127.0.0.1:8080'}), 404)

    def test_book_import_is_polled_and_session_scoped(self):
        with TemporaryDirectory() as folder, \
             patch.object(dashboard, 'args', SimpleNamespace(preview=False), create=True), \
             patch.object(dashboard, 'bot', SimpleNamespace(db=str(Path(folder) / 'chat.db')), create=True), \
             patch.object(dashboard, 'book_jobs', BookJobs(timeout=10, root=Path(folder) / 'jobs')):
            conn = HTTPConnection('127.0.0.1', self.server.server_port, timeout=3)
            self.addCleanup(conn.close)
            headers = {'Host': '127.0.0.1:8080', 'X-Pi': '1', 'X-Session': 'a', 'X-Book': 'a.txt'}
            conn.request('POST', '/book', b'Mira built Solis in 2018.', headers)
            response = conn.getresponse()
            self.assertEqual(response.status, 202)
            token = json.loads(response.read())['job']
            headers = {'Host': '127.0.0.1:8080', 'X-Pi': '1'}
            def poll(session):
                conn.request('POST', '/api', json.dumps(dict(action='bookJob', session=session, job=token)), headers)
                response = conn.getresponse()
                return response.status, json.loads(response.read())
            self.assertEqual(poll('b')[0], 400)
            deadline = time.monotonic() + 10
            while True:
                code, result = poll('a')
                if result.get('state') == 'done':
                    break
                self.assertLess(time.monotonic(), deadline)
                time.sleep(0.05)
            self.assertEqual(code, 200)
            self.assertIn('message', result)

    def test_local_rejects_untrusted_host(self):
        with patch.object(dashboard, 'args', SimpleNamespace(preview=False), create=True):
            self.assertEqual(self.request({'Host': 'evil.test'}), 403)
            self.assertEqual(self.request({'Host': '127.0.0.1:8080'}), 404)


class StudioRecovery(unittest.TestCase):
    def test_finished_job_recovered_after_restart(self):
        with TemporaryDirectory() as folder:
            studio = Studio(folder, dict(models={}, profiles={}))
            req = dict(action='train', steps=2, width=8, heads=2, context=4,
                       layers=1, merges=0, content='abcabc')
            studio.action(req)
            self.assertEqual(studio.job.wait(timeout=20), 0)
            self.assertTrue(studio.pending.exists())
            # Simulate losing the original in-memory Studio before status().
            config = dict(models={}, profiles={})
            restarted = Studio(folder, config)
            state = restarted.status()
            self.assertIn(studio.output.stem, state['versions'])
            self.assertEqual(state['records'][studio.output.stem]['steps'], 2)
            self.assertIn(studio.output.stem, config['models'])
            self.assertFalse(studio.pending.exists())
            self.assertEqual(restarted.status()['records'], state['records'])

    def test_catalog_reconciles_other_dashboard_recovery(self):
        with TemporaryDirectory() as folder:
            first_config, second_config = dict(models={}, profiles={}), dict(models={}, profiles={})
            first, second = Studio(folder, first_config), Studio(folder, second_config)
            root = Path(folder)
            (root / 'Run-1.job.json').write_text(json.dumps(dict(steps=2)))
            (root / 'Run-1.partial').write_bytes(b'weights')
            (root / 'Run-1.done').write_text('complete')
            first.status()
            self.assertNotIn('Run-1', second_config['models'])
            self.assertIn('Run-1', second.status()['versions'])
            self.assertIn('Run-1', second_config['models'])

    def test_recovery_retries_after_lineage_write_failure(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            studio = Studio(folder, dict(models={}, profiles={}))
            (root / 'Run-2.job.json').write_text(json.dumps(dict(steps=2)))
            (root / 'Run-2.partial').write_bytes(b'weights')
            (root / 'Run-2.done').write_text('complete')
            original = Path.replace
            def fail_lineage(path, target):
                if path.name == 'lineage.json.tmp':
                    raise OSError('simulated crash')
                return original(path, target)
            with patch.object(Path, 'replace', fail_lineage):
                with self.assertRaisesRegex(OSError, 'simulated crash'):
                    studio.status()
            self.assertTrue((root / 'Run-2.done').exists())
            self.assertEqual(studio.status()['records']['Run-2']['steps'], 2)

    def test_status_reads_bounded_log_tail(self):
        with TemporaryDirectory() as folder:
            studio = Studio(folder, dict(models={}, profiles={}))
            studio.log.write_text('x' * (2 * 1024 * 1024) + '\nstep 5: training loss 1.25\n')
            self.assertEqual(studio.status()['losses'], [[5.0, 1.25]])

    def test_status_cache_tracks_log_changes_and_returns_independent_results(self):
        with TemporaryDirectory() as folder:
            studio = Studio(folder, dict(models={}, profiles={}))
            studio.log.write_text('step 5: training loss 1.25\n')
            first = studio.status()
            self.assertEqual(first['losses'], [[5.0, 1.25]])
            first['losses'][0][1] = 999
            with patch('studio.re.match', side_effect=AssertionError('unchanged log reparsed')):
                self.assertEqual(studio.status()['losses'], [[5.0, 1.25]])
            with studio.log.open('a') as log:
                log.write('step 6: training loss 1.00\n')
            self.assertEqual(studio.status()['losses'][-1], [6.0, 1.0])
            # Same-size overwrite and atomic replacement both invalidate the cache.
            with patch('studio.monotonic', return_value=100):
                studio.log.write_text('step 7: training loss 3.00\n')
                self.assertEqual(studio.status()['losses'], [[7.0, 3.0]])
                studio.log.write_text('step 8: training loss 4.00\n')
            with patch('studio.monotonic', return_value=107):
                self.assertEqual(studio.status()['losses'], [[8.0, 4.0]])
            replacement = Path(folder) / 'replacement'
            replacement.write_text('step 9: training loss 5.00\n')
            replacement.replace(studio.log)
            self.assertEqual(studio.status()['losses'], [[9.0, 5.0]])
            studio.log.unlink()
            self.assertEqual(studio.status()['losses'], [])

    def test_real_trainer_lock_visible_after_restart(self):
        with TemporaryDirectory() as folder:
            first = Studio(folder, dict(models={}, profiles={}))
            req = dict(action='train', steps=100000, width=8, heads=2, context=4,
                       layers=1, merges=0, content='abcabc')
            first.action(req)
            try:
                second = Studio(folder, dict(models={}, profiles={}))
                self.assertTrue(second.status()['running'])
                self.assertFalse(second.status()['can_stop'])
                with self.assertRaisesRegex(ValueError, 'already in progress'):
                    second.action(req)
            finally:
                first.action(dict(action='stop'))
                first.status()

    def test_active_training_lock_survives_another_studio(self):
        with TemporaryDirectory() as folder:
            with (Path(folder) / 'training.lock').open('a') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                studio = Studio(folder, dict(models={}, profiles={}))
                self.assertTrue(studio.status()['running'])
                self.assertFalse(studio.status()['can_stop'])
                with self.assertRaisesRegex(ValueError, 'another dashboard'):
                    studio.action(dict(action='stop'))
                with self.assertRaisesRegex(ValueError, 'already in progress'):
                    studio.action(dict(action='train'))
            self.assertFalse(studio.status()['running'])


class WorkerLimits(unittest.TestCase):
    def test_worker_startup_timeout(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            model = root / 'model.grove'
            model.write_bytes(b'\0' * 28 + (32).to_bytes(4, 'little'))
            binary = root / 'worker'
            binary.write_text('#!/usr/bin/env python3\nimport time\ntime.sleep(10)\n')
            binary.chmod(0o755)
            with self.assertRaises(TimeoutError):
                Worker(model, executable=binary, timeout=0.1)

    def test_blocked_request_times_out_and_worker_is_closed(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            model = root / 'model.grove'
            model.write_bytes(b'\0' * 32)
            binary = root / 'worker'
            binary.write_text("#!/usr/bin/env python3\nimport sys, time\nsys.stdout.buffer.write(b'\\x01\\x00\\x00\\x00a')\nsys.stdout.flush()\ntime.sleep(10)\n")
            binary.chmod(0o755)
            worker = Worker(model, executable=binary, timeout=0.1)
            self.addCleanup(worker.close)
            with self.assertRaisesRegex(TimeoutError, 'request timed out'):
                worker.generate('a' * (1024 * 1024), 64)
            self.assertTrue(worker.closed)
            self.assertIsNotNone(worker.proc.poll())

    def test_malformed_worker_response_closes_worker(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            model = root / 'model.grove'
            model.write_bytes(b'\0' * 32)
            binary = root / 'worker'
            binary.write_text("#!/usr/bin/env python3\nimport sys\nsys.stdout.buffer.write(b'\\x01\\x00\\x00\\x00a');sys.stdout.flush()\nsys.stdin.buffer.read(5)\nsys.stdout.buffer.write(b'\\x01\\x00\\x00\\x00\\xff');sys.stdout.flush()\n")
            binary.chmod(0o755)
            worker = Worker(model, executable=binary, timeout=2)
            self.addCleanup(worker.close)
            with self.assertRaises(UnicodeDecodeError):
                worker.generate('a', 64)
            self.assertTrue(worker.closed)

    def test_worker_rejects_oversized_frame(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            model = root / 'model.grove'
            model.write_bytes(b'\0' * 32)
            binary = root / 'worker'
            binary.write_text("#!/usr/bin/env python3\nimport sys\nsys.stdout.buffer.write((16777217).to_bytes(4, 'little'))\nsys.stdout.flush()\n")
            binary.chmod(0o755)
            with self.assertRaisesRegex(ValueError, 'frame limit'):
                Worker(model, executable=binary, timeout=2)


if __name__ == '__main__':
    unittest.main()
