"""Application creation never edits live projects or executes model code locally."""
import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock,patch
import zipfile

from application_projects import ApplicationProjects,scaffolding,validate_files
from dashboard_applications import handle
from request_validation import validate_request,RequestValidationError
import rea_tools


class Projects(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.projects=ApplicationProjects(self.root,'owner')

    def create(self,kind='cli',paths=None):return self.projects.create(kind,'A useful application',paths)['id']

    def test_scaffold_resume_and_export_are_complete_and_session_scoped(self):
        identifier=self.create()
        self.assertEqual(self.projects.get(identifier)['status'],'planned')
        data=self.projects.generate(identifier)
        self.assertEqual(data['status'],'scaffolded')
        other=ApplicationProjects(self.root,'other')
        self.assertEqual(other.list()['projects'],[])
        with self.assertRaises(ValueError):other.get(identifier)
        resumed=ApplicationProjects(self.root,'owner')
        self.assertEqual(resumed.get(identifier)['revision'],data['revision'])
        with zipfile.ZipFile(io.BytesIO(resumed.export(identifier))) as archive:
            self.assertIn('app.py',archive.namelist())
            self.assertIn('test_app.py',archive.namelist())
            self.assertIn('README.md',archive.namelist())
            self.assertEqual(json.loads(archive.read('GROVE-PROJECT.json'))['revision'],data['revision'])

    def test_all_trusted_starters_have_passing_tests(self):
        # Only repository-authored templates execute here, never model output.
        for kind in ('cli','web','utility'):
            folder=self.root/kind;folder.mkdir()
            for name,content in scaffolding(kind,'Starter').items():(folder/name).write_text(content,encoding='utf8')
            result=subprocess.run([sys.executable,'-B','-m','unittest','discover','-v'],cwd=folder,capture_output=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stderr)

    def test_generation_creates_revision_without_overwriting_prior_manual_edits(self):
        identifier=self.create()
        before=self.projects.generate(identifier)
        old=self.projects._project(identifier)/'revisions'/before['revision']/'app.py'
        old.write_text('owner_note = 1\n',encoding='utf8')
        bot=Mock()
        bot.propose_code_batch.side_effect=lambda model,request,targets,refs,**kw:{name:('result = 42\n' if name=='app.py' else text) for name,text in targets.items()}
        after=self.projects.generate(identifier,bot,'coding')
        self.assertNotEqual(before['revision'],after['revision'])
        self.assertEqual(old.read_text(),'owner_note = 1\n')
        self.assertEqual(self.projects.files(identifier)['app.py'],'result = 42\n')
        self.assertTrue(all(call.kwargs['max_tokens']==4096 for call in bot.propose_code_batch.call_args_list))

    def test_failed_model_generation_does_not_publish_partial_revision(self):
        identifier=self.create();before=self.projects.generate(identifier)
        bot=Mock()
        bot.propose_code_batch.side_effect=ValueError('Model unavailable')
        with self.assertRaises(ValueError):self.projects.generate(identifier,bot,'coding')
        self.assertEqual(self.projects.get(identifier)['revision'],before['revision'])
        bot.propose_code_batch.side_effect=None
        bot.propose_code_batch.return_value={'unexpected.py':'x=1'}
        with self.assertRaises(ValueError):self.projects.generate(identifier,bot,'coding')
        self.assertEqual(self.projects.get(identifier)['revision'],before['revision'])

    def test_file_edit_requires_current_revision_and_clears_old_test_evidence(self):
        identifier=self.create();before=self.projects.generate(identifier)
        self.projects.test(identifier,runner=Mock(return_value={'status':0,'output':'synthetic'}))
        after=self.projects.generate(identifier,expected_revision=before['revision'],changes={'app.py':'answer=42\n'})
        self.assertIsNone(after['test_result'])
        with self.assertRaisesRegex(ValueError,'changed elsewhere'):
            self.projects.generate(identifier,expected_revision=before['revision'],changes={'app.py':'lost=1\n'})
        self.assertEqual(self.projects.get(identifier)['revision'],after['revision'])

    def test_invalid_names_sizes_and_syntax_rejected_before_publication(self):
        for name in ('../bad.py','/bad.py','nested/../bad.py','CON.txt','a:b.py','GROVE-PROJECT.json'):
            with self.subTest(name=name),self.assertRaises(ValueError):self.create(paths=[name])
        for files in ({'a.py':'def broken('},{'a.py':'x'*140000},{'A.py':'','a.py':''},{'a':'','a/b.py':''}):
            with self.assertRaises(ValueError):validate_files(files)
        with self.assertRaises(ValueError):self.create(paths=['x.py']*2)
        with self.assertRaises(ValueError):self.create(paths=[])

    def test_symlink_files_and_storage_are_not_followed(self):
        identifier=self.create();data=self.projects.generate(identifier)
        file=self.projects._project(identifier)/'revisions'/data['revision']/'app.py'
        file.unlink();file.symlink_to(self.root/'outside.py')
        with self.assertRaises(ValueError):self.projects.files(identifier)
        link=self.root/'linked';link.symlink_to(self.root,target_is_directory=True)
        self.assertEqual(ApplicationProjects(link,'owner').root,self.projects.root)
        outside=self.root/'different';outside.mkdir()
        (outside/'applications').symlink_to(self.root/'applications',target_is_directory=True)
        with self.assertRaises(ValueError):ApplicationProjects(outside,'owner')

    def test_test_evidence_bound_to_revision_and_no_host_fallback(self):
        identifier=self.create();self.projects.generate(identifier)
        runner=Mock(return_value={'status':1,'output':'synthetic failing test'})
        data=self.projects.test(identifier,runner=runner)
        self.assertEqual(data['test_result']['revision'],data['revision'])
        self.assertEqual(data['test_result']['evidence']['status'],1)
        with patch('code_runner.run_tests',side_effect=ValueError('Docker unavailable')):
            with self.assertRaisesRegex(ValueError,'Docker unavailable'):self.projects.test(identifier)

    def test_repair_is_bounded_and_stops_after_success(self):
        identifier=self.create();data=self.projects.generate(identifier)
        bot=Mock()
        with patch.object(self.projects,'test',return_value=dict(data,test_result={'evidence':{'status':0}})) as test:
            result=self.projects.repair(identifier,bot,'coding')
        test.assert_called_once();bot.propose_code_batch.assert_not_called()
        self.assertEqual(result['test_result']['evidence']['status'],0)
        with self.assertRaises(ValueError):self.projects.repair(identifier,bot,'coding',attempts=3)

    def test_operation_lock_rejects_overlapping_generation(self):
        identifier=self.create()
        project=self.projects._project(identifier)
        with self.projects._lock(project/'operation.lock'):
            with self.assertRaisesRegex(ValueError,'busy'):self.projects.generate(identifier)
        self.assertIsNone(self.projects.get(identifier)['revision'])

    def test_failed_repair_stops_after_two_revisions_and_three_test_runs(self):
        identifier=self.create();data=self.projects.generate(identifier)
        failure=dict(data,test_result={'evidence':{'status':1,'output':'synthetic failure'}})
        with patch.object(self.projects,'test',return_value=failure) as test, \
             patch.object(self.projects,'generate',return_value=data) as generate:
            result=self.projects.repair(identifier,Mock(),'coding')
        self.assertEqual(test.call_count,3)
        self.assertEqual(generate.call_count,2)
        self.assertEqual(result['test_result']['evidence']['status'],1)

    def test_add_rename_remove_and_restore_preserve_old_file_sets(self):
        identifier=self.create();first=self.projects.generate(identifier)
        original=self.projects.files(identifier)
        second=self.projects.generate(identifier,expected_revision=first['revision'],changes={'helpers.py':'value=42\n'})
        self.assertIn('helpers.py',self.projects.files(identifier))
        third=self.projects.generate(identifier,expected_revision=second['revision'],changes={'helpers.py':None,'lib/helpers.py':'value=43\n'})
        self.assertNotIn('helpers.py',self.projects.files(identifier))
        self.assertIn('lib/helpers.py',self.projects.files(identifier))
        history=self.projects.history(identifier)
        self.assertEqual(len(history['revisions']),3)
        self.assertEqual(history['current_revision'],third['revision'])
        restored=self.projects.restore(identifier,first['revision'],third['revision'])
        self.assertEqual(restored['status'],'restored')
        self.assertEqual(restored['restored_from'],first['revision'])
        self.assertEqual(restored['parent_revision'],third['revision'])
        self.assertNotEqual(restored['revision'],first['revision'])
        self.assertEqual(self.projects.files(identifier),original)
        self.assertIsNone(restored['test_result'])
        self.assertEqual(len(self.projects.history(identifier)['revisions']),4)

    def test_stale_restore_and_invalid_file_changes_do_not_publish(self):
        identifier=self.create();first=self.projects.generate(identifier)
        second=self.projects.generate(identifier,expected_revision=first['revision'],changes={'extra.py':'x=1\n'})
        with self.assertRaisesRegex(ValueError,'changed elsewhere'):
            self.projects.restore(identifier,first['revision'],first['revision'])
        for changes in ({'../outside.py':'x=1'},{'absent.py':None},{name:None for name in second['paths']}):
            with self.assertRaises(ValueError):self.projects.generate(identifier,expected_revision=second['revision'],changes=changes)
        self.assertEqual(self.projects.get(identifier)['revision'],second['revision'])
        self.assertEqual(len(self.projects.history(identifier)['revisions']),2)

    def test_legacy_current_revision_is_retained_when_history_is_first_created(self):
        import shutil
        identifier=self.create();first=self.projects.generate(identifier)
        shutil.rmtree(self.projects._project(identifier)/'history')
        self.assertEqual(len(self.projects.history(identifier)['revisions']),1)
        second=self.projects.generate(identifier,changes={'extra.py':'x=1\n'})
        self.assertEqual(len(self.projects.history(identifier)['revisions']),2)
        restored=self.projects.restore(identifier,first['revision'],second['revision'])
        self.assertNotIn('extra.py',self.projects.files(identifier))
        self.assertEqual(restored['restored_from'],first['revision'])

    def test_large_bounded_test_output_does_not_make_project_unreadable(self):
        identifier=self.create();self.projects.generate(identifier)
        self.projects.test(identifier,runner=Mock(return_value={'status':1,'output':'x'*65536}))
        self.assertEqual(len(self.projects.get(identifier)['test_result']['evidence']['output']),65536)
        self.assertEqual(len(self.projects.history(identifier)['revisions']),1)

    def test_dependency_inventory_never_follows_includes_or_runs_hooks(self):
        from project_dependencies import inventory
        result=inventory({'requirements.txt':'# comment\nrequests==2.32.5\n-r private.txt\nhttps://example.invalid/pkg.whl\n',
                          'pyproject.toml':'[project]\ndependencies = ["numpy<2"]\n[project.optional-dependencies]\ntest = ["pytest==8.0"]\n',
                          'package.json':'{"dependencies":{"example":"1.0.0"},"scripts":{"install":"do not run"}}'})
        specs=[row['specification'] for row in result['dependencies']]
        self.assertIn('requests==2.32.5',specs)
        self.assertIn('-r private.txt',specs)
        self.assertIn('numpy<2',specs)
        self.assertIn('example@1.0.0',specs)
        self.assertNotIn('do not run',specs)
        self.assertEqual(result['errors'],[])
        limited=inventory({'requirements.txt':'\n'.join('package'+str(i) for i in range(200))})
        self.assertEqual(len(limited['dependencies']),128)
        self.assertTrue(limited['limited'])
        self.assertTrue(inventory({'pyproject.toml':'not toml'})['errors'])

    def test_rea_evidence_is_recorded_without_changing_code(self):
        identifier=self.create(paths=['app.js']);data=self.projects.generate(identifier)
        report=self.projects.inspect(identifier,'app.js',inspector=Mock(return_value={'evidence':{'functions':[]}}))
        self.assertIn('evidence',report)
        self.assertEqual(self.projects.get(identifier)['revision'],data['revision'])
        self.assertEqual(self.projects.files(identifier)['app.js'],'')

    def test_api_preview_and_validation(self):
        with self.assertRaises(ValueError):handle(dict(action='appList',session='owner'),root=self.root,bot=None,preview=True)
        validate_request(dict(action='appCreate',session='owner',kind='cli',description='Useful app'))
        with self.assertRaises(RequestValidationError):validate_request(dict(action='appGenerate',session='owner',application='a'))
        result=handle(dict(action='appCreate',session='owner',kind='utility',description='A library'),root=self.root,bot=None)
        self.assertEqual(result['project']['status'],'planned')


class REA(unittest.TestCase):
    def test_missing_installation_does_not_download(self):
        with patch.dict('os.environ',{'GROVE_REA_CLI':''}):
            self.assertFalse(rea_tools.availability()['available'])
            with self.assertRaises(ValueError):rea_tools.inspect_javascript('const x=1')

    def test_pinned_version_and_fixed_command(self):
        with patch('rea_tools._command',return_value=['/installed/rea']),patch('rea_tools._run',side_effect=['7.1.0','{"functions":[]}']) as run:
            report=rea_tools.inspect_javascript('const x=1','app.js')
        self.assertEqual(report['version'],'7.1.0')
        self.assertEqual(run.call_args_list[0].args[0],['/installed/rea','--version'])
        command=run.call_args_list[1].args[0]
        self.assertEqual(command[1],'analyze-javascript-application')
        self.assertEqual(command[-1],'--json')
        self.assertNotIn('shell',str(run.call_args_list))

    def test_real_command_shape_uses_directory_and_temporary_package_wrapper(self):
        def respond(command,cwd,timeout):
            if '--version' in command:return '7.1.0'
            folder=Path(command[2])
            self.assertTrue(folder.is_dir())
            self.assertEqual((folder/'application.js').read_text(),'export const answer=42')
            self.assertEqual(json.loads((folder/'package.json').read_text())['main'],'application.js')
            return '{"summary":{}}'
        with patch('rea_tools._command',return_value=['/installed/rea']),patch('rea_tools._run',side_effect=respond):
            self.assertIn('evidence',rea_tools.inspect_javascript('export const answer=42'))

    def test_unexpected_version_or_output_refused(self):
        with patch('rea_tools._command',return_value=['/installed/rea']),patch('rea_tools._run',return_value='8.0.0'):
            with self.assertRaisesRegex(ValueError,'version mismatch'):rea_tools.inspect_javascript('let x=1')
        with patch('rea_tools._command',return_value=['/installed/rea']),patch('rea_tools._run',side_effect=['7.1.0','not JSON']):
            with self.assertRaises(ValueError):rea_tools.inspect_javascript('let x=1')
        with self.assertRaises(ValueError):rea_tools.inspect_javascript('x','program.exe')


class Planning(unittest.TestCase):
    def plan(self):
        return dict(summary='A small local utility',files=[dict(path='app.py',purpose='Application logic'),dict(path='test_app.py',purpose='Regression tests'),dict(path='README.md',purpose='Launch instructions')],acceptance=['Known input produces the expected output'],limitations=['No external service integration'])

    def test_plan_parser_discards_unrecognized_fields_and_checks_paths(self):
        from application_planning import validate_plan
        plan=self.plan();plan['commands']=['never execute']
        self.assertNotIn('commands',validate_plan(plan))
        for path in ('../escape.py','CON.txt','GROVE-PROJECT.json'):
            plan=self.plan();plan['files'][0]['path']=path
            with self.assertRaises(ValueError):validate_plan(plan)
        plan=self.plan();plan['files'][1]['path']='APP.py'
        with self.assertRaises(ValueError):validate_plan(plan)

    def test_model_plan_accepts_fenced_json_and_rejects_malformed_output(self):
        from application_planning import propose
        bot=Mock(cfg={'models':{'coding':'ollama:installed'}})
        bot._code_completion.return_value='```json\n'+json.dumps(self.plan())+'\n```'
        self.assertEqual(propose(bot,'coding','utility','Build a useful tool'),self.plan())
        bot._code_completion.assert_called_once()
        bot._code_completion.return_value='not a plan'
        with self.assertRaises(ValueError):propose(bot,'coding','utility','Build a useful tool')
        with self.assertRaises(ValueError):propose(bot,'missing','utility','Build a useful tool')

    def test_saved_plan_survives_creation_generation_and_export(self):
        with TemporaryDirectory() as root:
            projects=ApplicationProjects(root,'owner')
            data=projects.create('utility','A useful tool',plan=self.plan())
            self.assertEqual(data['plan'],self.plan())
            data=projects.generate(data['id'])
            bot=Mock()
            bot.propose_code_batch.side_effect=lambda model,request,targets,refs,**kw:dict(targets)
            generated=projects.generate(data['id'],bot,'coding')
            self.assertEqual(generated['plan'],self.plan())
            self.assertIn('Public plan:',bot.propose_code_batch.call_args.args[1])
            with zipfile.ZipFile(io.BytesIO(projects.export(data['id']))) as archive:
                self.assertEqual(json.loads(archive.read('GROVE-PROJECT.json'))['plan'],self.plan())

    def test_targeted_change_preserves_unselected_files_and_detects_stale_revision(self):
        with TemporaryDirectory() as root:
            projects=ApplicationProjects(root,'owner')
            data=projects.create('cli','A tool')
            first=projects.generate(data['id'])
            before=projects.files(data['id'])
            bot=Mock()
            bot.propose_code_batch.side_effect=lambda model,request,targets,refs,**kw:{name:'answer=42\n' for name in targets}
            changed=projects.generate(data['id'],bot,'coding','Implement the requested improvement',expected_revision=first['revision'],targets=['app.py'])
            self.assertEqual(projects.files(data['id'])['app.py'],'answer=42\n')
            for name in before:
                if name!='app.py':self.assertEqual(projects.files(data['id'])[name],before[name])
            bot.propose_code_batch.assert_called_once()
            self.assertIn('test_app.py',bot.propose_code_batch.call_args.args[3])
            with self.assertRaisesRegex(ValueError,'changed elsewhere'):
                projects.generate(data['id'],bot,'coding','Older request',expected_revision=first['revision'],targets=['app.py'])
            with self.assertRaises(ValueError):projects.generate(data['id'],bot,'coding',targets=['missing.py'])
            self.assertEqual(projects.get(data['id'])['revision'],changed['revision'])

    def test_custom_json_plan_creates_valid_placeholders_and_rejects_mismatched_paths(self):
        with TemporaryDirectory() as root:
            projects=ApplicationProjects(root,'owner')
            plan=self.plan();plan['files'].append(dict(path='package.json',purpose='Dependency declaration'))
            data=projects.create('web','A web app',plan=plan)
            projects.generate(data['id'])
            self.assertEqual(json.loads(projects.files(data['id'])['package.json']),{})
            with self.assertRaises(ValueError):projects.create('web','A web app',paths=['other.py'],plan=plan)
