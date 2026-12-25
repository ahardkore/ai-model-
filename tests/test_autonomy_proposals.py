"""Evidence-backed proposal preparation and opt-in draft PR publication, offline."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from autonomy_control import update_control
from autonomy_proposals import (Commands, _origin, _pr_url, candidate, git_patch, policy,
                                prepare_candidate, public, publish_candidate)
from autonomy_store import Store
from daily_improvement import experiment, validate_plan


class Proposals(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.source=self.root/'source';self.source.mkdir()
        (self.source/'app.py').write_text('value = 1\n')
        (self.source/'test_reference.py').write_text('# fixed reference\n')
        self.state=self.root/'state'
        self.plan=dict(evidence_workflow=True,benchmark_repetitions=2,tasks=[dict(
            goal='Correct a demonstrated bug',targets=['app.py'],references=['test_reference.py'])])
        self.draft=Mock(return_value={'app.py':'value = 2\n'})
        self.draft.propose_regression.return_value=dict(test='import unittest\n',rationale='A boundary defect',expected_failure='value is 1')
        self.draft.review_candidate.return_value=dict(verdict='approve',requires_owner_permission=False,concerns=[])
        def isolated(workspace):
            if workspace.read('test_grove_proposed_regression.py') is not None:
                return dict(status=1 if workspace.read('app.py')=='value = 1\n' else 0,output='synthetic',worker='same')
            return dict(status=0,output='synthetic',worker='same')
        self.test=Mock(side_effect=isolated)
        self.now=datetime(2026,12,22,tzinfo=timezone.utc)

    def run_experiment(self, plan=None, draft=None, test=None):
        return experiment(self.source,self.state,plan or self.plan,draft or self.draft,test or self.test,now=self.now)

    def identifier(self):
        result=self.run_experiment();self.assertEqual(result['state'],'awaiting_review')
        return result['experiment_id']

    def fake_git(self, remote='', existing=None, create_error=False):
        calls=[]
        base='a'*40;head='b'*40
        def run(args,cwd=None,data=None,local=False,check=True,env_extra=None):
            calls.append((args,cwd,env_extra))
            command=next((arg for arg in args[1:] if arg in ('clone','fetch','checkout','ls-tree','cat-file','add','diff','commit','rev-parse','ls-remote','push','remote','list','create')),'')
            output=b'';code=0
            if command=='rev-parse':
                output=(str(self.source)+'\n').encode() if '--show-toplevel' in args else (head+'\n').encode() if 'HEAD' in args else (base+'\n').encode()
            elif command=='remote':output=b'https://github.com/owner/repo.git\n'
            elif command=='clone':
                checkout=Path(args[-1]);checkout.mkdir();(checkout/'app.py').write_text('value = 1\n')
            elif command=='ls-tree':output=b'100644 blob '+b'c'*40+b'\tapp.py\0'
            elif command=='cat-file':output=b'value = 1\n'
            elif command=='ls-remote':output=remote.encode() if isinstance(remote,str) else remote
            elif command=='list':
                if existing is not None:
                    if isinstance(existing,list) and existing and isinstance(existing[0],list):value=existing.pop(0)
                    else:value=existing
                else:value=[]
                output=json.dumps(value).encode()
            elif command=='create':
                if create_error:code=1
                else:output=b'https://github.com/owner/repo/pull/7\n'
            return SimpleNamespace(returncode=code,stdout=output,stderr=b'')
        return SimpleNamespace(run=Mock(side_effect=run)),calls

    def publish(self, identifier, commands, **kwargs):
        with patch('autonomy_proposals.shutil.which',return_value='/bin/tool'):
            return publish_candidate(self.source,self.state,identifier,base='main',repository='owner/repo',commands=commands,**kwargs)

    def test_prepare_is_offline_idempotent_and_preserves_live_source(self):
        identifier=self.identifier()
        result=prepare_candidate(self.source,self.state,identifier)
        self.assertEqual(result['state'],'prepared')
        self.assertEqual(result['changed'],['app.py'])
        patch=Path(result['patch']).read_text()
        self.assertIn('diff --git a/app.py b/app.py',patch)
        self.assertIn('-value = 1',patch);self.assertIn('+value = 2',patch)
        self.assertEqual((self.source/'app.py').read_text(),'value = 1\n')
        self.assertEqual(prepare_candidate(self.source,self.state,identifier)['fingerprint'],result['fingerprint'])
        self.assertEqual(Store(self.state,readonly=True).get('proposal',identifier)['state'],'prepared')
        if os.name!='nt':self.assertEqual(Path(result['patch']).stat().st_mode & 0o777,0o600)

    def test_stale_source_and_tampered_evidence_are_rejected(self):
        identifier=self.identifier();folder=self.state/identifier
        (self.source/'app.py').write_text('value = 9\n')
        with self.assertRaisesRegex(ValueError,'Live source differs'):prepare_candidate(self.source,self.state,identifier)
        (self.source/'app.py').write_text('value = 1\n')
        originals=json.loads((folder/'originals.json').read_text());originals['app.py']='tampered'
        (folder/'originals.json').write_text(json.dumps(originals))
        with self.assertRaisesRegex(ValueError,'originals do not match'):prepare_candidate(self.source,self.state,identifier)
        (folder/'originals.json').write_text(json.dumps(dict(originals,**{'app.py':'value = 1\n'})))
        (folder/'changes.diff').write_text('tampered')
        with self.assertRaisesRegex(ValueError,'diff does not match'):prepare_candidate(self.source,self.state,identifier)

    def test_candidate_evidence_gates_and_path_validation(self):
        identifier=self.identifier();folder=self.state/identifier
        report=json.loads((folder/'report.json').read_text());report['reproduction']['candidate']['status']=1
        (folder/'report.json').write_text(json.dumps(report))
        with self.assertRaisesRegex(ValueError,'reproduction'):candidate(self.source,self.state,identifier)
        report['reproduction']['candidate']['status']=0;report['review']['requires_owner_permission']=True
        (folder/'report.json').write_text(json.dumps(report))
        with self.assertRaisesRegex(ValueError,'permission'):candidate(self.source,self.state,identifier)
        with self.assertRaisesRegex(ValueError,'exact experiment'):prepare_candidate(self.source,self.state,'../escape')

    def test_setup_failures_and_runner_faults_are_not_reproduction_evidence(self):
        identifier=self.identifier();folder=self.state/identifier
        path=folder/'report.json';report=json.loads(path.read_text())
        report['reproduction']['baseline']=dict(status=1,output='ERROR: test_setup\nModuleNotFoundError: No module named missing')
        path.write_text(json.dumps(report))
        with self.assertRaisesRegex(ValueError,'reproduction'):candidate(self.source,self.state,identifier)
        report['reproduction']['baseline']=dict(status=1,output='synthetic')
        report['candidate']=dict(status=0,message='Output limit reached.')
        path.write_text(json.dumps(report))
        with self.assertRaisesRegex(ValueError,'passing candidate'):candidate(self.source,self.state,identifier)

    def test_new_file_patch_is_git_applicable(self):
        plan=dict(tasks=[dict(goal='Add a file',targets=['new file.py'])])
        draft=Mock(return_value={'new file.py':'value = 2\n'})
        test=Mock(return_value={'status':0})
        result=self.run_experiment(plan,draft,test);identifier=result['experiment_id']
        prepared=prepare_candidate(self.source,self.state,identifier)
        patch=Path(prepared['patch']).read_text()
        self.assertIn('new file mode 100644',patch);self.assertIn('"a/new file.py"',patch)
        if shutil.which('git'):
            subprocess.run(['git','init','-q',str(self.source)],check=True,capture_output=True)
            checked=subprocess.run(['git','-C',str(self.source),'apply','--check',prepared['patch']],capture_output=True,text=True)
            self.assertEqual(checked.returncode,0,checked.stderr)

    @unittest.skipUnless(shutil.which('git'),'Git is required to check patch application')
    def test_empty_file_and_unicode_line_separator_patches_apply_exactly(self):
        plan=dict(tasks=[dict(goal='Add empty and unusual text',targets=['empty.py','unicode.txt'])])
        text='value = 1\u2028# preserved\n'
        draft=Mock(return_value={'empty.py':'','unicode.txt':text})
        result=self.run_experiment(plan,draft,Mock(return_value={'status':0}))
        prepared=prepare_candidate(self.source,self.state,result['experiment_id'])
        subprocess.run(['git','init','-q',str(self.source)],check=True,capture_output=True)
        subprocess.run(['git','-C',str(self.source),'apply',prepared['patch']],check=True,capture_output=True)
        self.assertEqual((self.source/'empty.py').read_bytes(),b'')
        self.assertEqual((self.source/'unicode.txt').read_bytes(),text.encode())

    def test_publish_is_draft_only_idempotent_and_never_touches_live_checkout(self):
        identifier=self.identifier();commands,calls=self.fake_git()
        result=self.publish(identifier,commands)
        self.assertEqual(result['state'],'published');self.assertEqual(result['number'],7);self.assertTrue(result['draft'])
        self.assertEqual(result['url'],'https://github.com/owner/repo/pull/7')
        pushes=[args for args,_,_ in calls if 'push' in args]
        self.assertEqual(len(pushes),1);self.assertIn('HEAD:refs/heads/grove/improvement-'+identifier,pushes[0])
        self.assertNotIn('--force',pushes[0]);self.assertFalse(any('merge' in args for args,_,_ in calls))
        creates=[args for args,_,_ in calls if 'create' in args]
        self.assertEqual(len(creates),1);self.assertIn('--draft',creates[0])
        commits=[(args,env) for args,_,env in calls if 'commit' in args]
        self.assertEqual(commits[0][1]['GIT_AUTHOR_DATE'],self.now.isoformat())
        self.assertEqual(commits[0][1]['GIT_COMMITTER_DATE'],self.now.isoformat())
        self.assertEqual((self.source/'app.py').read_text(),'value = 1\n')
        count=len(calls);self.assertEqual(self.publish(identifier,commands),result);self.assertEqual(len(calls),count)

    @unittest.skipUnless(shutil.which('git'),'Git is required for isolated checkout integration')
    def test_real_git_checkout_pushes_only_to_an_offline_bare_remote(self):
        identifier=self.identifier();remote=self.root/'remote.git'
        def git(*args,cwd=self.source):
            return subprocess.run(['git',*args],cwd=cwd,check=True,capture_output=True,text=True).stdout.strip()
        git('init','--quiet','--initial-branch=main')
        git('add','app.py','test_reference.py')
        git('-c','user.name=Fixture','-c','user.email=fixture@localhost','commit','--quiet','-m','baseline')
        git('init','--quiet','--bare','--initial-branch=main',str(remote))
        git('remote','add','origin','https://github.com/owner/repo.git')
        git('push','--quiet',str(remote),'HEAD:refs/heads/main')
        original=git('rev-parse','HEAD');live=git('status','--porcelain')
        calls=[];real=Commands()
        def offline(args,**kwargs):
            calls.append(args)
            if args[0]=='gh':
                if 'list' in args:return SimpleNamespace(returncode=0,stdout=b'[]',stderr=b'')
                if 'create' in args:return SimpleNamespace(returncode=0,stdout=b'https://github.com/owner/repo/pull/11\n',stderr=b'')
                raise AssertionError(args)
            if any(value in args for value in ('fetch','ls-remote','push')):
                args=[str(remote) if value=='origin' else value for value in args]
            return real.run(args,**kwargs)
        commands=SimpleNamespace(run=offline)
        result=self.publish(identifier,commands,require_evidence=True)
        branch='grove/improvement-'+identifier
        self.assertEqual(result['base_commit'],original);self.assertTrue(result['draft'])
        self.assertEqual(git('--git-dir='+str(remote),'rev-parse',branch),result['commit'])
        self.assertEqual(git('--git-dir='+str(remote),'show',branch+':app.py'),'value = 2')
        self.assertEqual(git('rev-parse','HEAD'),original);self.assertEqual(git('status','--porcelain'),live)
        self.assertEqual(git('branch','--show-current'),'main')
        self.assertFalse(any('--force' in args or 'merge' in args for args in calls))
        count=len(calls);self.assertEqual(self.publish(identifier,commands,require_evidence=True),result);self.assertEqual(len(calls),count)
        receipt=Store(self.state,readonly=True).get('proposal',identifier)
        self.assertEqual(receipt['commit'],result['commit'])

    def test_remote_conflict_is_not_overwritten(self):
        identifier=self.identifier();commands,calls=self.fake_git(remote='d'*40+'\trefs/heads/grove/improvement-'+identifier+'\n')
        with self.assertRaisesRegex(ValueError,'refusing to overwrite'):self.publish(identifier,commands)
        self.assertFalse(any('push' in args for args,_,_ in calls))
        self.assertEqual(Store(self.state,readonly=True).get('proposal',identifier)['state'],'publication_failed')

    def test_existing_pr_is_recovered_without_duplicate(self):
        identifier=self.identifier();branch='grove/improvement-'+identifier
        commands,calls=self.fake_git(remote='b'*40+'\trefs/heads/'+branch+'\n',existing=[dict(number=8,url='https://github.com/owner/repo/pull/8')])
        result=self.publish(identifier,commands)
        self.assertEqual(result['number'],8)
        self.assertFalse(any('push' in args or 'create' in args for args,_,_ in calls))

    def test_existing_pr_filters_foreign_heads_and_preserves_owner_ready_state(self):
        identifier=self.identifier();branch='grove/improvement-'+identifier
        foreign=dict(number=8,url='https://github.com/owner/repo/pull/8',headRepository={'name':'repo','owner':{'login':'other'}})
        own=dict(number=9,url='https://github.com/owner/repo/pull/9',isDraft=False,headRepository={'name':'repo','nameWithOwner':'owner/repo'})
        commands,calls=self.fake_git(remote='b'*40+'\trefs/heads/'+branch+'\n',existing=[foreign,own])
        result=self.publish(identifier,commands)
        self.assertEqual(result['number'],9);self.assertFalse(result['draft'])
        self.assertFalse(any('push' in args or 'create' in args for args,_,_ in calls))

    def test_base_content_mismatch_blocks_commit_and_push(self):
        identifier=self.identifier();commands,calls=self.fake_git();original=commands.run.side_effect
        def mismatch(args,**kwargs):
            if 'cat-file' in args:return SimpleNamespace(returncode=0,stdout=b'value = 9\n',stderr=b'')
            return original(args,**kwargs)
        commands.run.side_effect=mismatch
        with self.assertRaisesRegex(ValueError,'Git base differs'):self.publish(identifier,commands)
        self.assertFalse(any('commit' in args or 'push' in args for args,_,_ in calls))

    def test_create_race_reconciles_existing_pr(self):
        identifier=self.identifier();commands,calls=self.fake_git(existing=[[],[dict(number=9,url='https://github.com/owner/repo/pull/9')]],create_error=True)
        result=self.publish(identifier,commands)
        self.assertEqual(result['number'],9)
        self.assertEqual(sum('create' in args for args,_,_ in calls),1)

    def test_owner_pause_and_origin_mismatch_block_publication(self):
        identifier=self.identifier();commands,calls=self.fake_git()
        update_control(self.state,paused=True)
        with self.assertRaisesRegex(ValueError,'Paused'):self.publish(identifier,commands)
        self.assertFalse(calls)
        update_control(self.state,paused=False)
        original=commands.run.side_effect
        def mismatch(args,**kwargs):
            if 'remote' in args and 'get-url' in args:
                return SimpleNamespace(returncode=0,stdout=b'https://github.com/other/repo.git\n')
            return original(args,**kwargs)
        commands.run.side_effect=mismatch
        with self.assertRaisesRegex(ValueError,'origin must'):self.publish(identifier,commands)
        self.assertFalse(any('clone' in args or 'push' in args for args,_,_ in calls))

    def test_automatic_publication_requires_explicit_policy_and_evidence(self):
        self.assertEqual(policy({'enabled':False}),{'enabled':False})
        for value in ({'enabled':True},{'enabled':'yes'},{'enabled':False,'repository':'../bad'}):
            with self.assertRaises(ValueError):policy(value)
        with self.assertRaisesRegex(ValueError,'evidence_workflow'):
            validate_plan(dict(self.plan,evidence_workflow=False,proposal_pr={'enabled':True,'repository':'owner/repo'}))
        plan=dict(tasks=[dict(goal='Change app',targets=['app.py'])])
        result=self.run_experiment(plan,Mock(return_value={'app.py':'value = 2\n'}),Mock(return_value={'status':0}))
        with self.assertRaisesRegex(ValueError,'reproduction and independent review'):
            candidate(self.source,self.state,result['experiment_id'],require_evidence=True)

    def test_automatic_publication_rejects_changed_test_targets_even_without_report_flag(self):
        (self.source/'test_target.py').write_text('# original\n')
        plan=dict(self.plan,tasks=[dict(goal='Change a test',targets=['test_target.py'])])
        draft=Mock(return_value={'test_target.py':'# changed\n'})
        draft.propose_regression.return_value=dict(test='import unittest\n',rationale='A boundary defect',expected_failure='old')
        draft.review_candidate.return_value=dict(verdict='approve',requires_owner_permission=False,concerns=[])
        def isolated(workspace):
            proposed=workspace.read('test_grove_proposed_regression.py') is not None
            return dict(status=1 if proposed and workspace.root.name=='reproduction-baseline' else 0,worker='same')
        result=self.run_experiment(plan,draft,Mock(side_effect=isolated));identifier=result['experiment_id']
        self.assertEqual(result['state'],'awaiting_review')
        folder=self.state/identifier;report=json.loads((folder/'report.json').read_text());report.pop('test_files_changed')
        (folder/'report.json').write_text(json.dumps(report))
        with self.assertRaisesRegex(ValueError,'cannot change test files'):candidate(self.source,self.state,identifier,require_evidence=True)
        self.assertEqual(prepare_candidate(self.source,self.state,identifier)['state'],'prepared')

    def test_daily_opt_in_calls_publisher_only_for_passing_candidates(self):
        plan=dict(self.plan,proposal_pr={'enabled':True,'repository':'owner/repo','base':'main'})
        commands,_=self.fake_git()
        from autonomy_proposals import publish_candidate as real_publish
        def publish_offline(source,root,identifier,**kwargs):
            self.assertEqual(json.loads((root/identifier/'report.json').read_text())['state'],'awaiting_review')
            self.assertEqual(json.loads((root/'latest.json').read_text())['state'],'awaiting_review')
            return real_publish(source,root,identifier,commands=commands,**kwargs)
        with patch('autonomy_proposals.publish_candidate',side_effect=publish_offline) as publish, \
             patch('autonomy_proposals.shutil.which',return_value='/bin/tool'):
            result=self.run_experiment(plan)
        self.assertEqual(result['proposal']['state'],'published')
        self.assertEqual(result['proposal']['number'],7)
        self.assertTrue(publish.call_args.kwargs['require_evidence'])
        self.assertEqual(publish.call_args.kwargs['repository'],'owner/repo')
        self.assertTrue(any(event['stage']=='proposal' for event in result['events']))

    def test_public_fields_and_remote_validation(self):
        self.assertEqual(_origin('git@github.com:owner/repo.git'),'owner/repo')
        self.assertEqual(_origin('ssh://git@github.com/owner/repo.git'),'owner/repo')
        self.assertIsNone(_origin('https://token@github.com/owner/repo.git'))
        self.assertIsNone(_origin('https://example.com/owner/repo.git'))
        self.assertIsNone(_pr_url('https://github.com/other/repo/pull/1','owner/repo'))
        self.assertEqual(public({'state':'prepared','secret':'omit','error':'x'*1000})['error'],'x'*500)
        self.assertNotIn('secret',public({'state':'prepared','secret':'omit'}))

    def test_git_errors_never_expose_remote_output(self):
        with patch('autonomy_proposals.subprocess.run',return_value=SimpleNamespace(returncode=1,stdout=b'',stderr=b'token=secret')):
            with self.assertRaises(ValueError) as error:Commands().run(['git','push','origin','branch'])
        self.assertNotIn('secret',str(error.exception))


if __name__=='__main__':unittest.main()
