"""Reliability workflows, approval gates, expiry and safe deterministic routes."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json
import unittest
from unittest.mock import Mock, patch
from reasoning_tools import handle, tool_route, memory_context, verify, evaluate_cases

class ReasoningTools(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.bot=SimpleNamespace(db=Path(self.temp.name)/'session.db',cfg={'models':{}},_code_completion=Mock(return_value='Review'))
    def call(self, command, session='owner'):
        return handle(self.bot,session,'/coach '+command,'Local tools')
    def data(self, command, value):
        return self.call(command+' '+json.dumps(value))
    def test_deterministic_routes_and_ambiguity(self):
        self.assertEqual(tool_route('calculate 3*(4+5)')[1],'27')
        self.assertEqual(tool_route('convert 1 ft to m')[1],'0.3048 m')
        self.assertIn('source unit',tool_route('convert 10 to kg')[1])
        self.assertEqual(tool_route('convert 1 m to kg')[0],'Clarification')
        self.assertIsNone(tool_route('delete all my files'))
        self.assertIsNone(tool_route('calculate __import__("os")'))
    def test_percentage_and_named_units_are_checked_without_model(self):
        self.assertEqual(tool_route('What is 15 percent of 200?'),('Percentage · checked tool','30'))
        self.assertEqual(tool_route('Calculate 12.5% of 80'),('Percentage · checked tool','10'))
        self.assertEqual(tool_route('What percent of 32 is 8?'),('Percentage · checked tool','25%'))
        self.assertEqual(tool_route('What percent of 0 is 8?')[0],'Clarification')
        self.assertEqual(tool_route('convert 2 hours to minutes?'),('Unit conversion · checked tool','120 minutes'))
        self.assertEqual(tool_route('convert 3 feet to inches'),('Unit conversion · checked tool','36 inches'))
        self.assertEqual(tool_route('convert 1 m to kg')[0],'Clarification')
    def test_approved_memory_expiry_isolation_and_deletion(self):
        with self.assertRaises(ValueError): self.data('memory set',dict(id='units',text='Metric'))
        self.data('memory set',dict(id='units',text='Metric',days=1,approved=True))
        self.assertEqual(memory_context(self.bot.db,'owner'),'Metric')
        self.assertEqual(memory_context(self.bot.db,'other'),'')
        self.assertIn('expires',self.call('memory list'))
        import database
        with database.connect(self.bot.db) as db:
            db.execute("UPDATE notes SET body=?",(json.dumps(dict(text='expired',approved=True,expires='2000-01-01')),))
        self.assertEqual(memory_context(self.bot.db,'owner'),'')
        self.call('memory delete units'); self.assertEqual(self.call('memory list'),'No records.')
    def test_plan_dependency_approval_resume_and_isolation(self):
        self.data('plan new',dict(id='build',approved=True,steps=[dict(text='Review'),dict(text='Build',depends=[1])]))
        with self.assertRaises(ValueError): self.call('plan done build 1')
        self.call('plan approve build 2')
        with self.assertRaises(ValueError): self.call('plan done build 2')
        self.call('plan approve build 1'); self.call('plan done build 1')
        self.call('plan done build 1') # idempotent tracking, no actions run
        self.assertIn('done',self.call('plan done build 2'))
        with self.assertRaises(ValueError): self.call('plan show build','other')
        self.bot._code_completion.assert_not_called()
    def test_plan_rejects_cycles_and_requires_fresh_approval_after_block(self):
        with self.assertRaises(ValueError): self.data('plan new',dict(id='bad',approved=True,steps=[dict(text='a',depends=[1])]))
        self.data('plan new',dict(id='good',approved=True,steps=[dict(text='a')]))
        self.call('plan approve good 1'); self.call('plan block good 1')
        with self.assertRaises(ValueError): self.call('plan done good 1')
    def test_corrections_run_only_read_only_routes_and_export(self):
        self.data('cases add',dict(id='calc',question='calculate 2+2',expected='4',approved=True))
        self.data('cases add',dict(id='unsafe',question='/clear',expected='ok',approved=True))
        results=json.loads(self.call('cases run'))
        self.assertEqual([r['status'] for r in results],['pass','unsupported'])
        self.assertIn('calculate 2+2',self.call('cases export'))
        self.assertEqual(self.call('cases list','other'),'No records.')
        self.call('cases delete calc')
        self.assertNotIn('calculate',self.call('cases list'))
    def test_verification_checks_and_optional_single_model_review(self):
        value=dict(question='calculate 2+2',answer='5',requirements=['4'])
        result=verify(self.bot,'Local tools',value)
        self.assertIn('Exact answer match: False',result); self.assertIn('Text not found',result)
        self.bot._code_completion.assert_not_called()
        self.bot.cfg['models']['Chat']='ollama:local'
        result=verify(self.bot,'Chat',dict(value,model_check=True))
        self.assertIn('may be wrong',result); self.bot._code_completion.assert_called_once()
        with self.assertRaises(ValueError): verify(self.bot,'Chat',dict(value,requirements='4'))
    def test_evidence_quotations_sources_and_paraphrases(self):
        from knowledge import rebuild
        folder=Path(self.temp.name)/'docs'; folder.mkdir()
        (folder/'guide.md').write_text('The automobile needs service.\n\nBattery voltage is 5 V.\n\nBattery voltage is 12 V.')
        index=Path(self.temp.name)/'index.db'; rebuild(folder,index)
        self.bot.cfg['index']=str(index)
        result=self.call('evidence car service')
        self.assertIn('automobile needs service',result); self.assertIn('[S1] guide.md',result)
        self.assertIn('not a verified answer',result)
        self.assertIn('No matching',self.call('evidence zzzzzzzzzzzz'))
        conflict=self.call('evidence battery voltage')
        self.assertIn('5 V',conflict); self.assertIn('12 V',conflict)
        self.assertIn('Possible disagreement',conflict)
    def test_evidence_ranks_coverage_and_explains_partial_matches(self):
        from knowledge import rebuild
        folder=Path(self.temp.name)/'docs'; folder.mkdir()
        (folder/'distractor.md').write_text('The car is blue. The car is old. The car is parked. The car is quiet.')
        (folder/'reference.md').write_text('The automobile has four wheels.')
        index=Path(self.temp.name)/'index.db'; rebuild(folder,index)
        self.bot.cfg['index']=str(index)
        result=self.call('evidence car wheels')
        self.assertIn('[S1] reference.md',result); self.assertIn('Top excerpt matches: car, wheels',result)
        result=self.call('evidence wheels quantumunicorn')
        self.assertIn('No excerpt matched every query term',result); self.assertIn('Top excerpt matches: wheels',result)
        self.assertIn('No matching',self.call('evidence the and what'))
        self.assertIn('No matching',self.call('evidence quantumunicorn'))
        with self.assertRaisesRegex(ValueError,'2,000'): self.call('evidence '+'x'*2001)

    def test_evidence_numeric_disagreements_are_cited_and_ignore_equivalent_values(self):
        from evidence_retrieval import disagreements
        hits=[('one','The battery voltage is 5.0 V.'),('two','Battery voltage is 5 V.'),
              ('three','Battery voltage is 12 V.'),('four','Motor speed is 5 V.')]
        result=disagreements(hits)
        self.assertEqual(len(result),1)
        self.assertEqual(result[0][0],'battery voltage')
        self.assertEqual(result[0][1],[('5.0','V',[1,2]),('12','V',[3])])
        from knowledge import rebuild
        folder=Path(self.temp.name)/'docs'; folder.mkdir()
        (folder/'voltage.md').write_text('Battery voltage is 5 V.\n\nThe battery voltage is 12 V.')
        index=Path(self.temp.name)/'index.db'; rebuild(folder,index); self.bot.cfg['index']=str(index)
        report=self.call('evidence battery voltage')
        self.assertIn('5 V [S1]',report); self.assertIn('12 V [S2]',report)

    def test_evidence_deduplicates_indexes_and_keeps_strict_candidates(self):
        from knowledge import rebuild, search
        folder=Path(self.temp.name)/'docs'; folder.mkdir()
        for i in range(18):
            (folder/f'noise{i:02}.md').write_text('Battery battery battery battery battery battery battery battery battery battery.')
        (folder/'signal.md').write_text('Battery voltage is 12 V.')
        index=Path(self.temp.name)/'index.db'; rebuild(folder,index)
        self.bot.cfg.update(index=str(index),studio_index=str(index))
        self.assertEqual(search(index,'battery voltage',all_terms=True,limit=12),[('signal.md','Battery voltage is 12 V.')])
        report=self.call('evidence battery voltage')
        self.assertIn('[S1] signal.md',report); self.assertEqual(report.count('signal.md'),1)
        with self.assertRaisesRegex(ValueError,'1–30'): search(index,'battery',limit=31)

    def test_model_advice_never_installs(self):
        for amount,expected in [(500,'built-in'),(1800,'compact'),(4000,'standard'),(6000,'capable'),(10000,'advanced'),(18000,'large')]:
            with patch('hardware.report',return_value={'memory_mib':{'MemAvailable':amount}}):
                result=self.call('models')
                self.assertIn(expected,result); self.assertIn('disk space is not RAM',result)
                if amount < 8000:
                    self.assertNotIn('Dolphin',result)
                else:
                    self.assertIn('Dolphin 3.0 8B',result); self.assertIn('Qwen2.5-Coder 7B',result)
                if amount < 16000:
                    self.assertNotIn('Qwen2.5-Coder 14B',result)
                else:
                    self.assertIn('Qwen2.5-Coder 14B',result)
                self.assertNotIn('Qwen3-Coder 30B',result)
        for amount,expected in ((8191,False),(8192,True),(16383,False),(16384,True),(24575,False),(24576,True)):
            with self.subTest(amount=amount), patch('hardware.report',return_value={'memory_mib':{'MemAvailable':amount}}):
                result=self.call('models')
                model='Dolphin 3.0 8B' if amount<16000 else 'Qwen2.5-Coder 14B' if amount<24000 else 'Qwen3-Coder 30B'
                self.assertEqual(model in result,expected)
        self.bot._code_completion.assert_not_called()
    def test_stored_records_follow_workspace_backup_and_clear(self):
        from workspace import project
        from memory import history
        self.data('memory set',dict(id='units',text='Metric',approved=True))
        backup=project(self.bot.db,'owner',dict(action='backup'))
        self.assertTrue(backup['notes'])
        project(self.bot.db,'restored',dict(action='restore',data=backup))
        self.assertEqual(memory_context(self.bot.db,'restored'),'Metric')
        history(self.bot.db,'owner',clear=True)
        self.assertEqual(memory_context(self.bot.db,'owner'),'')
        self.assertEqual(memory_context(self.bot.db,'restored'),'Metric')
    def test_benchmark_is_repeatable_and_passes(self):
        from reasoning_eval import run
        report=run(); self.assertEqual(report,run()); self.assertEqual(report['passed'],report['total'])

    def test_bad_inputs_do_not_persist_or_invoke_review(self):
        for command in ('memory set []','memory set {"id":"a","text":"x","approved":true,"days":true}',
                        'plan new {"id":"a","approved":true,"steps":[{"text":"a"},{"text":"b","depends":[3]}]}'):
            with self.subTest(command=command),self.assertRaises(ValueError): self.call(command)
        self.assertEqual(self.call('memory list'),'No records.')
        self.assertEqual(self.call('plan list'),'No records.')
        with self.assertRaises(ValueError):
            verify(self.bot,'Local tools',dict(question='q',answer='a',model_check='true'))
        self.bot._code_completion.assert_not_called()

    def test_assistant_uses_coach_and_natural_tools_without_model(self):
        from assistant import Assistant
        bot=Assistant(dict(models={},profiles={'Default':''}),self.bot.db)
        with patch.object(bot,'load_engine') as load:
            route,result=bot.ask('convert 25 cm to m','owner','Local tools','Default')
            self.assertIn('Unit conversion',route); self.assertEqual(result,'0.25 m')
            route,result=bot.ask('/coach verify {"question":"calculate 2+2","answer":"4"}','owner','Local tools','Default')
            self.assertIn('Reliability',route); self.assertIn('Exact answer match: True',result)
            load.assert_not_called()
