"""Regression coverage for the repository audit; synthetic inputs only."""
import json
import os
from pathlib import Path
import stat
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import database
from book_jobs import BookJobs
from code_workspace import check_syntax
from memory import history_page, messages
from workspace import project


class AuditRegressions(unittest.TestCase):
    def test_database_is_private_under_ordinary_umask(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)/'session.db'
            old = os.umask(0o022)
            try:
                with database.connect(path):
                    pass
            finally:
                os.umask(old)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            path.chmod(0o644)
            with database.connect(path):
                pass
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_snapshot_is_private_without_starting_container(self):
        import code_runner
        observed = []
        def launch(command, **kwargs):
            mount = command[command.index('--mount')+1]
            root = Path(mount.split('src=',1)[1].split(',dst=',1)[0])
            observed.extend([stat.S_IMODE(root.stat().st_mode),
                             stat.S_IMODE((root/'nested'/'private.py').stat().st_mode),
                             stat.S_IMODE((root/'nested').stat().st_mode)])
            raise OSError('test stub; no container started')
        workspace = SimpleNamespace(list_files=lambda **kw:dict(files=['nested/private.py'],errors=[],limited=False),
                                    read=lambda name:'print(1)')
        with patch('code_runner.available',return_value=(True,'local-image')),patch('code_runner.subprocess.Popen',side_effect=launch):
            with self.assertRaises(ValueError):
                code_runner.run_tests(workspace)
        self.assertEqual(observed, [0o700,0o600,0o700])

    def test_conversion_underflow_and_legitimate_temperature_zero(self):
        from science07 import convert
        with self.assertRaisesRegex(ValueError,'underflow'):
            convert('1e-320 nm to m')
        self.assertEqual(convert('32 F to C'),'0 C')

    def test_computed_underflow(self):
        from subject_tools import calculate
        with self.assertRaisesRegex(ValueError,'underflow'):
            calculate('mechanical','torque 1e-200 N, 1e-200 m')
        self.assertIn('10 N*m',calculate('mechanical','torque 20 N, 0.5 m'))

    def test_prompt_mandatory_budget_and_explicit_capacity(self):
        tokenizer = lambda data:list(data)
        with self.assertRaisesRegex(ValueError,'context budget'):
            messages('q'*900,'',[],tokenizer)
        self.assertEqual(len(messages('q'*900,'',[],tokenizer,budget=1000)),1)
        self.assertEqual(len(messages('q','',[('x'*1000,'a')],tokenizer)),1)

    def test_mixed_case_coach_note_edit_and_remove(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)/'db'
            title = 'grove-coach/memory/Units'
            with database.connect(path) as db, db:
                db.execute('INSERT INTO notes VALUES(?,?,?)',('s',title,'old'))
            project(path,'s',dict(action='saveEntry',table='notes',title=title,body='new'))
            with database.connect(path) as db:
                self.assertEqual(db.execute('SELECT title,body FROM notes').fetchall(),[(title,'new')])
            project(path,'s',dict(action='removeEntry',table='notes',title=title))
            with database.connect(path) as db:
                self.assertEqual(db.execute('SELECT count(*) FROM notes').fetchone()[0],0)

    def test_job_result_shapes(self):
        with TemporaryDirectory() as folder:
            jobs=BookJobs(root=folder)
            token='A'*32
            job=Path(folder)/token
            job.mkdir()
            metadata=job/'metadata.json'
            metadata.write_text(json.dumps(dict(session='s',label='Import')))
            for result in ([],None,1):
                (job/'result.json').write_text(json.dumps(result))
                self.assertIn('error',jobs.get(token,'s'))
            (job/'result.json').write_text('{"state":"unexpected","message":"ok"}')
            self.assertEqual(jobs.get(token,'s')['state'],'done')
            for result in ({},[],None):
                metadata.write_text(json.dumps(result))
                with self.assertRaisesRegex(ValueError,'Unknown job'):
                    jobs.get(token,'s')

    def test_python_context_errors_are_not_syntax_ok(self):
        for source in ('return 1','break','await task()','nonlocal x'):
            self.assertIn('Syntax issue',check_syntax('a.py',source))
        self.assertIn('syntax OK',check_syntax('a.py','x = 1'))

    def test_maximum_turn_id_is_visible(self):
        with TemporaryDirectory() as folder:
            path=Path(folder)/'db'
            with database.connect(path) as db, db:
                db.execute('INSERT INTO turns VALUES(?,?,?,?)',(2**63-1,'s','q','a'))
            self.assertEqual(history_page(path,'s')['turns'],[['q','a']])
            self.assertEqual(history_page(path,'s',before=2**63-1)['turns'],[])

    def test_task_desired_state_is_idempotent(self):
        with TemporaryDirectory() as folder:
            path=Path(folder)/'db'
            project(path,'s',dict(action='addTask',body='task'))
            with database.connect(path) as db:
                identifier=db.execute('SELECT id FROM work').fetchone()[0]
            request=dict(action='toggleTask',id=identifier,done=True)
            project(path,'s',request)
            project(path,'s',request)
            with database.connect(path) as db:
                self.assertEqual(db.execute('SELECT done FROM work').fetchone()[0],1)

    def test_docx_paragraphs_preserve_nested_text(self):
        from io import BytesIO
        from books import docx_sections
        stream=BytesIO(b'<w:document xmlns:w="word"><w:body><w:p><w:r><w:t>one</w:t></w:r></w:p><w:p><w:r><w:t>two</w:t></w:r></w:p></w:body></w:document>')
        self.assertEqual(list(docx_sections(stream)),[('body','one\n'),('body','two\n')])

    def test_dns_resolution_is_subprocess_bounded(self):
        from internet import bounded_connection
        with patch('internet.subprocess.run',side_effect=subprocess.TimeoutExpired('resolver',5)) as run:
            with self.assertRaisesRegex(OSError,'DNS'):
                bounded_connection(('api.github.com',443),timeout=0.1)
            self.assertEqual(run.call_args.kwargs['timeout'],0.1)


class RecoveryRegression(unittest.TestCase):
    def test_bad_manifest_does_not_prevent_other_recovery(self):
        from studio import Studio
        with TemporaryDirectory() as folder:
            root=Path(folder)
            for name, manifest in [('Run-bad','[]'),('Run-good','{"steps":1}')]:
                (root/(name+'.done')).touch()
                (root/(name+'.job.json')).write_text(manifest)
                (root/(name+'.partial')).write_bytes(b'synthetic output')
            studio=Studio(root,dict(models={},profiles={}))
            with self.assertWarnsRegex(UserWarning,'Run-bad'):
                studio.recover()
            self.assertTrue((root/'Run-bad.job.json').exists())
            self.assertTrue((root/'Run-good.npz').exists())
            self.assertIn('Run-good',studio.cfg['models'])


if __name__ == '__main__':
    unittest.main()
