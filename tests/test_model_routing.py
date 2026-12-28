"""General chat and coding/application model routing and budgets, offline."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from assistant import Assistant
from application_planning import propose
from application_projects import ApplicationProjects


class ModelRouting(unittest.TestCase):
    def setUp(self):
        self.folder=TemporaryDirectory();self.addCleanup(self.folder.cleanup)
        self.root=Path(self.folder.name)
        self.config={'models':{'Ollama':'ollama:installed','Remote':'cluster:worker-tag'},'profiles':{},
                     'cluster_inventory':str(self.root/'cluster.json'),'cluster_state':str(self.root/'cluster-state')}
        self.bot=Assistant(self.config,self.root/'assistant.db')

    def test_ollama_receives_default_and_explicit_budgets(self):
        with patch('ollama88.HTTPConnection') as factory:
            response=factory.return_value.getresponse.return_value
            response.status=200
            response.readline.return_value=b'{"message":{"content":"ok"},"done":true}\n'
            self.assertEqual(self.bot._code_completion('Ollama','ollama:installed','policy','prompt'),'ok')
            self.assertEqual(json.loads(factory.return_value.request.call_args.args[2])['options']['num_predict'],768)
            for budget in (1024,2048,4096):
                self.assertEqual(self.bot._code_completion('Ollama','ollama:installed','policy','prompt',max_tokens=budget),'ok')
                payload=json.loads(factory.return_value.request.call_args.args[2])
                self.assertEqual(payload['options']['num_predict'],budget)
                self.assertEqual(payload['model'],'installed')

    def test_application_planning_generation_and_review_route_cluster(self):
        plan=dict(summary='A small utility',files=[dict(path='app.py',purpose='Application logic'),dict(path='test_app.py',purpose='Regression tests'),dict(path='README.md',purpose='Launch instructions')],acceptance=['Known input works'],limitations=['No external services'])
        def complete(tag,question,policy,max_tokens=None):
            self.assertEqual(tag,'worker-tag')
            if max_tokens==2048:
                return json.dumps(plan)
            if max_tokens==4096:
                targets=json.loads(question)['targets']
                return json.dumps({'files':[dict(path=name,content=content) for name,content in targets.items()]})
            return json.dumps(dict(verdict='uncertain',concerns=['Inspect independently'],requires_owner_permission=False))
        with patch('cluster_client.Cluster') as factory,patch.object(self.bot,'load_engine',side_effect=AssertionError('local file fallback')):
            cluster=factory.return_value;cluster.complete.side_effect=complete
            self.assertEqual(propose(self.bot,'Remote','utility','Build a utility'),plan)
            projects=ApplicationProjects(self.root,'owner')
            identifier=projects.create('utility','Build a utility')['id']
            projects.generate(identifier)
            projects.generate(identifier,self.bot,'Remote',targets=['app.py'])
            review=projects.review(identifier,self.bot,'Remote')
            self.assertEqual(review['result']['verdict'],'uncertain')
            self.assertEqual([call.kwargs['max_tokens'] for call in cluster.complete.call_args_list],[2048,4096,768])
            self.assertTrue(all(call.args[0]=='worker-tag' for call in cluster.complete.call_args_list))
            self.assertEqual(factory.call_args_list[0].args,(self.root/'cluster.json',self.root/'cluster-state'))

    def test_research_planning_and_assessment_route_cluster_with_budgets(self):
        from internet_research import ResearchLibrary
        from research_tasks import run
        library=ResearchLibrary(self.root,'owner')
        note=library.record('What does the API support?', [dict(kind='web',title='Reference',url='https://example.test/reference',version='v1',text='Supports Unicode input.',truncated=False)])
        def complete(tag,question,policy,max_tokens=None):
            if max_tokens==1024:
                return json.dumps(dict(missing_information=['Support for Unicode'],queries=['API Unicode support']))
            return json.dumps(dict(verdict='supported',explanation='The supplied reference states support.',citations=[dict(source=1,quote='Supports Unicode input.')]))
        with patch('cluster_client.Cluster') as factory,patch('web_access.search',return_value={'results':[]}),patch.object(self.bot,'load_engine',side_effect=AssertionError('local file fallback')):
            cluster=factory.return_value;cluster.complete.side_effect=complete
            self.assertEqual(run(library,'What does the API support?',self.bot,'Remote',{'internet':{'enabled':True}})['status'],'no_readable_evidence')
            self.assertEqual(library.assess(note['id'],self.bot,'Remote',{'internet':{'enabled':True}})['assessment']['verdict'],'supported')
            self.assertEqual([call.kwargs['max_tokens'] for call in cluster.complete.call_args_list],[1024,2048])
            self.assertTrue(all(call.args[0]=='worker-tag' for call in cluster.complete.call_args_list))

    def test_cluster_relative_paths_and_default_ledger(self):
        home=Path(__import__('assistant').__file__).resolve().parent
        config={'models':{'Remote':'cluster:worker-tag'},'cluster_inventory':'owner/cluster.json','cluster_state':'owner/state'}
        bot=Assistant(config,'assistant.db')
        with patch('cluster_client.Cluster') as factory:
            factory.return_value.complete.return_value='ok'
            self.assertEqual(bot._code_completion('Remote','cluster:worker-tag','policy','prompt'),'ok')
            self.assertEqual(factory.call_args.args,(home/'owner/cluster.json',home/'owner/state'))
            del config['cluster_inventory'];del config['cluster_state']
            bot._code_completion('Remote','cluster:worker-tag','policy','prompt')
            self.assertEqual(factory.call_args.args,(home/'cluster.json',home/'grove-data/improvement'))
            bot.db=home/'assistant.db'
            bot._code_completion('Remote','cluster:worker-tag','policy','prompt')
            self.assertEqual(factory.call_args.args,(home/'cluster.json',home/'grove-data/improvement'))

    def test_general_chat_routes_cluster_without_loading_a_local_engine(self):
        from memory import history_page
        self.bot.cfg['profiles']['Default']='Owner profile'
        with patch('cluster_client.Cluster') as factory,patch.object(self.bot,'load_engine',side_effect=AssertionError('local file fallback')):
            cluster=factory.return_value;cluster.complete.return_value='remote answer'
            self.assertEqual(self.bot.ask('hello','owner','Remote','Default'),('Remote','remote answer'))
            self.assertEqual(cluster.complete.call_args.args[:2],('worker-tag','hello'))
            self.assertIn('Separate evidence from assumptions',cluster.complete.call_args.args[2])
            self.assertIn('Owner profile',cluster.complete.call_args.args[2])
            self.assertEqual(cluster.complete.call_args.kwargs,{})
            self.assertEqual(self.bot.ask('hello','owner','Remote','Default'),('Remote','remote answer'))
            self.assertEqual(cluster.complete.call_args.kwargs,{'recent':[('hello','remote answer')]})
            self.assertEqual(self.bot.ask('hello','other','Remote','Default'),('Remote','remote answer'))
            self.assertEqual(cluster.complete.call_args.kwargs,{})
        self.assertEqual(history_page(self.bot.db,'owner')['turns'],[['hello','remote answer'],['hello','remote answer']])
        self.assertEqual(history_page(self.bot.db,'other')['turns'],[['hello','remote answer']])

    def test_dashboard_accepts_configured_cluster_chat_model(self):
        from request_validation import validate_request
        request=dict(action='ask',session='owner',text='hello',model='Remote',profile='Default')
        self.assertEqual(validate_request(request,self.config),request)

    def test_general_chat_grounding_and_failure_preserve_history(self):
        from memory import history_page
        with patch('cluster_client.Cluster') as factory,patch.object(self.bot,'load_engine',side_effect=AssertionError('local file fallback')), \
             patch('assistant.search',return_value=[('source.txt','A cited excerpt.')]), \
             patch('assistant.books.search',return_value=[]),patch('assistant.packs08.evidence',return_value=[]):
            cluster=factory.return_value;cluster.complete.return_value='grounded answer'
            route,answer=self.bot.ask('/ground hello','owner','Remote','Default')
            self.assertEqual(route,'Grounded · Remote')
            self.assertEqual(answer,'grounded answer\n\nRetrieved evidence:\n[source.txt] A cited excerpt.')
            self.assertEqual(cluster.complete.call_args.args[1],'hello')
            self.assertIn('[source.txt] A cited excerpt.',cluster.complete.call_args.args[2])
            self.assertEqual(history_page(self.bot.db,'owner')['turns'],[['/ground hello',answer]])
            cluster.complete.side_effect=ValueError('worker unavailable')
            with self.assertRaisesRegex(ValueError,'worker unavailable'):
                self.bot.ask('hello','failed','Remote','Default')
            cluster.complete.side_effect=None;cluster.complete.return_value=''
            with self.assertRaisesRegex(ValueError,'no answer'):
                self.bot.ask('hello','empty','Remote','Default')
            self.assertEqual(history_page(self.bot.db,'failed')['turns'],[])
            self.assertEqual(history_page(self.bot.db,'empty')['turns'],[])

    def test_missing_cluster_is_explicit_for_chat_and_code_without_a_local_engine(self):
        with patch.object(self.bot,'load_engine',wraps=self.bot.load_engine) as load:
            with self.assertRaisesRegex(ValueError,'Register a worker'):
                self.bot.propose_code('Remote','app.py','Change it','')
            with self.assertRaisesRegex(ValueError,'Register a worker'):
                self.bot.ask('hello','owner','Remote','Default')
            load.assert_not_called()
        self.config['models']['Remote']='cluster:'
        with self.assertRaisesRegex(ValueError,'after cluster:'):
            self.bot._code_completion('Remote','cluster:','policy','prompt')

    def test_coding_drafting_and_inspection_explanations_route_cluster(self):
        with patch('cluster_client.Cluster') as factory,patch.object(self.bot,'load_engine',side_effect=AssertionError('local file fallback')):
            cluster=factory.return_value;cluster.complete.return_value='answer'
            self.assertEqual(self.bot.propose_code('Remote','app.py','Change it',''),'answer')
            self.assertEqual(self.bot.explain_code_inspection('Remote',{'path':'app.py'},'What is it?'),'answer')
            self.assertEqual([call.kwargs['max_tokens'] for call in cluster.complete.call_args_list],[768,768])
            self.assertTrue(all(call.args[0]=='worker-tag' for call in cluster.complete.call_args_list))

    def test_gguf_still_receives_requested_budget(self):
        self.config['models']['GGUF']='model.gguf'
        engine=Mock();engine.create_chat_completion.return_value={'choices':[{'message':{'content':'ok'}}]}
        def load(model):self.bot.engine=engine
        with patch.object(self.bot,'load_engine',side_effect=load):
            self.assertEqual(self.bot._code_completion('GGUF','model.gguf','policy','prompt',max_tokens=2048),'ok')
        self.assertEqual(engine.create_chat_completion.call_args.kwargs['max_tokens'],2048)


if __name__=='__main__':unittest.main()
