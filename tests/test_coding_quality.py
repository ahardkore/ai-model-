"""Coding-quality signals must not masquerade as independent execution evidence."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock,patch

from application_projects import ApplicationProjects
from coding_quality import inspect,source_digest,is_test_path,guidance


class Quality(unittest.TestCase):
    def test_stubs_and_weak_assertions_are_advisory(self):
        files={'app.py':'def missing():\n    pass\n\ndef other():\n    raise NotImplementedError()\n',
               'test_app.py':'import unittest\nclass Tests(unittest.TestCase):\n    def test_nothing(self):\n        self.assertEqual(1,1)\n'}
        result=inspect(files,dict(kind='utility',revision='a'))
        categories={row['category'] for row in result['findings']}
        self.assertIn('possible_stub',categories)
        self.assertIn('weak_assertion',categories)
        self.assertIn('missing_instructions',categories)
        self.assertEqual(result['test_state'],'not_run')
        self.assertNotIn('score',result)
        self.assertIn('no generated code was executed',result['limitations'][0])

    def test_test_evidence_requires_matching_revision_source_and_integer_success(self):
        files={'app.py':'x=1\n'}
        project=dict(kind='utility',revision='a',test_result=dict(revision='a',source_digest=source_digest(files),evidence={'status':0}))
        self.assertEqual(inspect(files,project)['test_state'],'passed')
        self.assertEqual(inspect({'app.py':'x=2\n'},project)['test_state'],'stale_or_unbound')
        project['test_result']['revision']='older'
        self.assertEqual(inspect(files,project)['test_state'],'stale_or_unbound')
        project['test_result']['revision']='a'
        project['test_result']['evidence']['status']=False
        self.assertEqual(inspect(files,project)['test_state'],'failed_or_unknown')

    def test_test_path_detection_and_bounded_findings(self):
        for name in ('test_app.py','tests/helpers.py','src/component.spec.js','lib/value_test.py'):
            self.assertTrue(is_test_path(name))
        self.assertFalse(is_test_path('app.py'))
        result=inspect({'app.py':'\n'.join('def stub'+str(i)+'(): pass' for i in range(100))},dict(kind='cli'))
        self.assertEqual(len(result['findings']),80)
        self.assertTrue(result['findings_limited'])
        self.assertIn('argparse',guidance('cli'))
        self.assertIn('relative browser API',guidance('web'))

    def test_real_assertions_are_not_called_constant_comparisons(self):
        result=inspect({'test_app.py':'from app import transform\nimport unittest\nclass Tests(unittest.TestCase):\n def test_real(self):\n  self.assertEqual(transform(" a "),"a")\n'},dict(kind='utility'))
        self.assertEqual(result['obvious_assertions'],1)
        self.assertNotIn('weak_assertion',{row['category'] for row in result['findings']})


class ProjectQuality(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.projects=ApplicationProjects(self.temp.name,'owner')
        self.project=self.projects.create('utility','Provide useful transformations')
        self.identifier=self.project['id']
        self.data=self.projects.generate(self.identifier)

    def test_test_digest_detects_manual_changes_without_revision_change(self):
        self.projects.test(self.identifier,runner=Mock(return_value={'status':0,'output':'synthetic'}))
        self.assertEqual(self.projects.quality(self.identifier)['test_state'],'passed')
        path=self.projects._project(self.identifier)/'revisions'/self.data['revision']/'app.py'
        path.write_text('def transform(text):\n    return "changed"\n')
        self.assertEqual(self.projects.quality(self.identifier)['test_state'],'stale_or_unbound')

    def test_generation_receives_rubric_and_does_not_claim_tests_ran(self):
        bot=Mock()
        bot.propose_code_batch.side_effect=lambda model,request,targets,refs,**kw:dict(targets)
        self.projects.generate(self.identifier,bot,'coding')
        self.assertIn('Coding quality guidance:',bot.propose_code_batch.call_args.args[1])
        self.assertEqual(self.projects.quality(self.identifier)['test_state'],'not_run')
        self.assertIn('starter_marker',{row['category'] for row in self.projects.quality(self.identifier)['findings']})

    def test_automatic_repair_keeps_tests_as_read_only_references(self):
        bot=Mock()
        bot.propose_code_batch.side_effect=lambda model,request,targets,refs,**kw:dict(targets)
        fake=dict(self.data,test_result={'evidence':{'status':1,'output':'synthetic'}})
        with patch.object(self.projects,'test',return_value=fake):
            self.projects.repair(self.identifier,bot,'coding',attempts=1)
        for call in bot.propose_code_batch.call_args_list:
            self.assertNotIn('test_app.py',call.args[2])
            self.assertIn('test_app.py',call.args[3])

    def test_review_is_fresh_advisory_bound_and_invalidated_by_edits(self):
        bot=Mock(cfg={'models':{'reviewer':'ollama:installed'}})
        bot._code_completion.return_value=json.dumps(dict(verdict='changes_requested',concerns=['Starter behavior is not the requested implementation'],requires_owner_permission=False))
        result=self.projects.review(self.identifier,bot,'reviewer')
        self.assertEqual(result['result']['authority'],'advisory only')
        self.assertEqual(result['result']['model'],'reviewer')
        self.assertEqual(self.projects.quality(self.identifier)['review_state'],'current')
        prompt=json.loads(bot._code_completion.call_args.args[3])
        self.assertEqual(prompt['evidence']['test_state'],'not_run')
        self.assertIn('rubric',prompt['task'])
        self.projects.generate(self.identifier,changes={'notes.txt':'New revision\n'})
        self.assertEqual(self.projects.quality(self.identifier)['review_state'],'not_run')

    def test_oversized_review_reports_uncertainty_without_submitting_partial_source(self):
        self.projects.generate(self.identifier,changes={'large.txt':'x'*30000})
        bot=Mock(cfg={'models':{'reviewer':'ollama:installed'}})
        result=self.projects.review(self.identifier,bot,'reviewer')
        self.assertEqual(result['result']['verdict'],'uncertain')
        bot._code_completion.assert_not_called()

    def test_malformed_review_does_not_create_approval(self):
        bot=Mock(cfg={'models':{'reviewer':'ollama:installed'}})
        bot._code_completion.return_value='not JSON'
        with self.assertRaises(ValueError):self.projects.review(self.identifier,bot,'reviewer')
        self.assertEqual(self.projects.quality(self.identifier)['review_state'],'not_run')
