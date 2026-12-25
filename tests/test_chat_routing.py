"""Opt-in live-chat routing, handoffs, progress and history without live models."""
import io
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from assistant import Assistant
from chat_routing import AUTO, Handoff, Run, RoutingConflict, candidates, category, declined, defaults, load, observe, save, snapshot, validate
from memory import history, history_page, last_routing
from request_validation import RequestValidationError, validate_request


class ChatRouting(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory(); self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.config = {'models':{'General':'ollama:general','Coder':'ollama:coder','Writer':'ollama:writer','Remote':'cluster:worker'},
                       'profiles':{'Default':'Owner style'},'packs_db':str(self.root/'packs.db'),'index':False,
                       'chat_routing_root':str(self.root/'routing')}
        self.bot = Assistant(self.config, self.root/'assistant.db')

    def settings(self, **changes):
        data = defaults(); data.update(enabled=True, default='General', models=['General','Coder','Writer'], routes={'coding':'Coder','research':'','writing':'Writer'})
        data.update(changes); return data

    def enable(self, **changes):
        return save(self.bot.routing_root(), self.settings(**changes), self.config['models'])

    def test_defaults_validation_and_remote_consent(self):
        self.assertEqual(load(self.bot.routing_root()), defaults())
        self.assertFalse(snapshot(self.bot.routing_root(), self.config['models'])['available'])
        for data in (self.settings(models=['General','General']), self.settings(models=['General']*9), self.settings(default='Missing'),
                     self.settings(routes={'other':'General'}), self.settings(models=['General','Remote']), self.settings(handoff=1),
                     self.settings(revision=True), self.settings(extra='no')):
            with self.subTest(data=data), self.assertRaises(ValueError): validate(data,self.config['models'])
        allowed = self.settings(models=['General','Remote'], routes={'coding':'Remote'}, allow_remote=True)
        self.assertEqual(validate(allowed,self.config['models'])['routes']['coding'],'Remote')
        self.assertEqual(snapshot(self.bot.routing_root(),self.config['models'])['models'][-1],dict(name='Remote',remote=True))

    def test_private_settings_revision_and_conflict_preserve_previous(self):
        first = self.enable(); self.assertEqual(first['revision'],1)
        path = self.bot.routing_root()/'chat-routing.json'
        self.assertEqual(load(self.bot.routing_root()),first)
        if __import__('os').name != 'nt': self.assertEqual(path.stat().st_mode & 0o777,0o600)
        with self.assertRaises(RoutingConflict): save(self.bot.routing_root(),self.settings(),self.config['models'])
        self.assertEqual(load(self.bot.routing_root()),first)
        second = save(self.bot.routing_root(),dict(first,revision=1,enabled=False),self.config['models'])
        self.assertEqual(second['revision'],2); self.assertFalse(second['enabled'])

    def test_category_routes_and_sticky_followup_only_for_allowed_models(self):
        settings = self.settings()
        self.assertEqual(category('Write a Python function'), 'coding')
        self.assertEqual(category('Find sources and citations'), 'research')
        self.assertEqual(category('Draft an email'), 'writing')
        self.assertEqual(category('continue', [('Write a Python function','answer')]), 'coding')
        self.assertEqual(candidates(settings,self.config['models'],'Write a Python function')[1],['Coder','General'])
        self.assertEqual(candidates(settings,self.config['models'],'Draft an email')[1],['Writer','General'])
        self.assertEqual(candidates(settings,self.config['models'],'hello')[1],['General','Coder'])
        last = dict(category='coding',selected='Writer')
        self.assertEqual(candidates(settings,self.config['models'],'continue', [('Write a Python function','answer')],last)[1][0],'Writer')
        self.assertEqual(candidates(settings,self.config['models'],'hello',[],last)[1][0],'General')
        self.assertEqual(candidates(self.settings(handoff=False),self.config['models'],'hello')[1],['General'])
        aliased = dict(self.config['models'],Alias='ollama:general')
        self.assertEqual(candidates(self.settings(models=['General','Alias']),aliased,'hello')[1],['General'])

    def test_task_intent_and_short_followups_are_distinguished_from_topic_changes(self):
        cases = {'Rewrite the error message in this email':'writing', 'Find primary sources for climate policy':'research',
                 'Fix the source code':'coding', 'What is a postal code?':'general', 'What is the Java island climate?':'general',
                 'Explain Python functions':'coding', 'Proofread the article':'writing'}
        for text, expected in cases.items():
            with self.subTest(text=text): self.assertEqual(category(text), expected)
        for text in ('why?', 'how?', 'how so?', 'yes', 'go on please', 'give me an example', 'make it shorter', 'Can you elaborate?'):
            with self.subTest(text=text):
                self.assertTrue(__import__('chat_routing').followup(text))
                self.assertEqual(category(text, [('Write a Python function','answer')]), 'coding')
        for text in ('new topic: climate', 'What about climate?', 'let’s talk about travel', 'forget that; write an email'):
            with self.subTest(text=text): self.assertFalse(__import__('chat_routing').followup(text))
        self.assertEqual(category('continue', [('new topic: climate','answer'),('Write a Python function','old')]), 'general')
        self.assertEqual(category('Reference that earlier message', [('Write a Python function','answer')]), 'coding')
        last = dict(category='writing',selected='Writer',state='done')
        self.assertEqual(candidates(self.settings(),self.config['models'],'continue', [('Find sources and citations','answer')],last)[1][0],'General')
        self.assertEqual(candidates(self.settings(),self.config['models'],'why?', [('Draft an email','answer')],last)[1][0],'Writer')

    def test_invalid_configured_entries_are_hidden_and_do_not_block_valid_fallback(self):
        configured = dict(self.config['models'], Broken='', Empty=None)
        self.enable(models=['General','Coder'],routes={'coding':'Coder'})
        self.assertNotIn('Broken', [row['name'] for row in snapshot(self.bot.routing_root(),configured)['models']])
        self.assertNotIn('Empty', [row['name'] for row in snapshot(self.bot.routing_root(),configured)['models']])
        self.assertTrue(snapshot(self.bot.routing_root(),configured)['available'])
        self.assertEqual(candidates(self.settings(models=['General','Broken','Coder']),configured,'hello')[1],['General','Coder'])

    def test_marker_ignores_closed_examples_but_keeps_explicit_partial_handoffs(self):
        from chat_routing import marker
        example = 'Example:\n```text\nGROVE_HANDOFF: literal example\n```\nFinal answer.'
        self.assertIsNone(marker(example)); self.assertEqual(declined(example),(None,''))
        self.assertIsNotNone(marker(example+'\nGROVE_HANDOFF: actual limitation'))
        self.assertIsNotNone(marker('```python\nprint(1)\nGROVE_HANDOFF: cannot finish'))
        with self.assertRaises(Handoff) as caught:
            observe('Partial\nGROVE_HANDOFF: outside capability\nignored')
        self.assertEqual(caught.exception.partial,'Partial')
        self.assertEqual(caught.exception.reason,'outside capability')

    def test_remote_fallback_is_explicit_and_never_silently_local(self):
        config = dict(self.config['models'],Remote2='cluster:second')
        settings = self.settings(default='Remote',models=['Remote','Remote2','General'],routes={'coding':''},allow_remote=True)
        self.assertEqual(candidates(settings,config,'hello')[1],['Remote','Remote2'])
        self.assertEqual(candidates(self.settings(models=['General','Remote'],allow_remote=True),config,'hello')[1],['General','Remote'])
        with self.assertRaisesRegex(ValueError,'cluster models explicitly'):
            candidates(self.settings(default='Remote',models=['Remote','General']),config,'hello')

    def test_off_rejects_model_chat_but_keeps_tools_and_manual_models(self):
        with patch('ollama88.complete') as complete:
            with self.assertRaisesRegex(ValueError,'Auto chat is off'): self.bot.ask('hello','owner',AUTO,'Default')
            self.assertEqual(self.bot.ask('calculate 2 + 2','owner',AUTO,'Default')[1],'4')
            complete.assert_not_called()
            complete.return_value='manual'
            self.assertEqual(self.bot.ask('hello','owner','General','Default'),('General','manual'))
            self.assertNotIn('on_chunk',complete.call_args.kwargs)

    def test_handoff_preserves_history_partial_and_records_one_final_turn(self):
        self.enable(); history(self.bot.db,'owner',append=('Earlier','Prior answer'))
        calls=[]
        def complete(tag,question,policy,recent,*args,**kwargs):
            calls.append((tag,question,policy,list(recent),kwargs))
            if tag=='coder':
                self.assertIn('GROVE_HANDOFF',policy)
                kwargs['on_chunk']('Partial explanation\nGROVE_HANDOFF: outside capability')
            return 'Final answer'
        with patch('ollama88.complete',side_effect=complete):
            route,answer=self.bot.ask('Write a Python function','owner',AUTO,'Default',routing_id='request-1')
        self.assertEqual((route,answer),('Auto · coding · Coder → General','Final answer'))
        self.assertEqual([row[0] for row in calls],['coder','general'])
        self.assertEqual(calls[0][3],[('Earlier','Prior answer')]); self.assertEqual(calls[1][3],calls[0][3])
        self.assertIn('Partial explanation',calls[1][2]); self.assertNotIn('GROVE_HANDOFF',calls[1][2])
        self.assertEqual(history_page(self.bot.db,'owner')['turns'],[['Earlier','Prior answer'],['Write a Python function','Final answer']])
        metadata=history_page(self.bot.db,'owner')['turn_routes']
        self.assertIsNone(metadata[0]); self.assertEqual(metadata[1]['attempts'],[dict(model='Coder',status='declined',reason='model requested a capability handoff'),dict(model='General',status='answered')])
        self.assertEqual(last_routing(self.bot.db,'owner'),metadata[1])
        self.assertEqual(metadata[1]['selection_reason'],'configured coding route')
        self.assertEqual(metadata[1]['handoff_reason'],'outside capability')
        self.assertIsNone(last_routing(self.bot.db,'other'))
        self.assertEqual(self.bot.routing_progress('owner','request-1')['state'],'done')
        self.assertIsNone(self.bot.routing_progress('other','request-1'))

    def test_live_progress_is_visible_before_fallback_and_scoped(self):
        self.enable()
        def complete(tag,question,policy,recent,*args,**kwargs):
            if tag=='general':
                self.assertEqual(self.bot.routing_progress('owner','live')['selected'],'General')
                return 'GROVE_HANDOFF: outside capability'
            data=self.bot.routing_progress('owner','live')
            self.assertEqual(data['selected'],'Coder'); self.assertEqual(data['state'],'running')
            self.assertEqual(data['attempts'][0]['status'],'declined')
            return 'ok'
        with patch('ollama88.complete',side_effect=complete):
            self.assertEqual(self.bot.ask('hello','owner',AUTO,'Default',routing_id='live')[1],'ok')
        self.assertIsNone(self.bot.routing_progress('owner','different'))
        self.assertIsNone(self.bot.routing_progress('other','live'))

    def test_safe_failures_fallback_once_and_failed_attempts_are_not_history(self):
        self.enable()
        with patch('ollama88.complete',side_effect=[ValueError('model unavailable'),'fallback']):
            self.assertEqual(self.bot.ask('hello','owner',AUTO,'Default')[1],'fallback')
        with patch('ollama88.complete',side_effect=[ValueError('first failure'),ValueError('second failure')]) as complete:
            with self.assertRaisesRegex(ValueError,'General failed; Coder failed: second failure'):
                self.bot.ask('hello','failed',AUTO,'Default')
            self.assertEqual(complete.call_count,2)
        self.assertEqual(history_page(self.bot.db,'failed')['turns'],[])
        self.assertEqual(self.bot.chat_routing['state'],'error')
        self.assertTrue(self.bot.chat_routing['switched'])
        with patch('ollama88.complete',side_effect=ValueError('Question and system instructions exceed the conversation context budget')) as complete:
            with self.assertRaisesRegex(ValueError,'context budget'):
                self.bot.ask('hello','context',AUTO,'Default')
            self.assertEqual(complete.call_count,1)

    def test_generic_safety_refusal_is_not_a_capability_handoff(self):
        self.enable()
        with patch('ollama88.complete',return_value='I can’t help with that request.') as complete:
            route,answer=self.bot.ask('hello','owner',AUTO,'Default')
        self.assertEqual(route,'Auto · general · General'); self.assertEqual(answer,'I can’t help with that request.')
        self.assertEqual(complete.call_count,1)
        self.assertEqual(declined('I cannot provide harmful instructions.'),(None,''))
        self.assertEqual(declined('I am not capable of this task.'),('declined',''))

    def test_cluster_uncertain_errors_are_not_replayed(self):
        self.config['models']['Remote2']='cluster:second'
        self.enable(default='Remote',models=['Remote','Remote2'],routes={},allow_remote=True)
        with patch('cluster_client.Cluster') as factory:
            factory.return_value.complete.side_effect=ValueError('Remote job deadline exceeded; reconcile opaque')
            with self.assertRaisesRegex(ValueError,'reconcile'):
                self.bot.ask('hello','owner',AUTO,'Default')
            self.assertEqual(factory.return_value.complete.call_count,1)

    def test_history_clear_and_manual_turn_do_not_keep_stale_routing(self):
        self.enable(handoff=False)
        with patch('ollama88.complete',return_value='auto'):
            self.bot.ask('hello','owner',AUTO,'Default')
        self.assertIsNotNone(last_routing(self.bot.db,'owner'))
        with patch('ollama88.complete',return_value='manual'):
            self.bot.ask('hello','owner','General','Default')
        self.assertIsNone(last_routing(self.bot.db,'owner'))
        self.assertEqual(history_page(self.bot.db,'owner')['turn_routes'][1],None)
        history(self.bot.db,'owner',clear=True)
        self.assertEqual(history_page(self.bot.db,'owner')['turns'],[])
        self.assertIsNone(last_routing(self.bot.db,'owner'))

    def test_transport_auto_is_chat_only_and_routing_ids_are_bounded(self):
        request=dict(action='ask',session='owner',text='hello',model='Auto',profile='Default',routing_id='abc-123')
        self.assertEqual(validate_request(request,self.config),request)
        for value in ('', 'bad value', 'x'*65):
            with self.subTest(value=value), self.assertRaises(RequestValidationError): validate_request(dict(request,routing_id=value),self.config)
        with self.assertRaises(RequestValidationError): validate_request(dict(action='writePassage',session='owner',model='Auto',instruction='x',notes='',excerpt=''),self.config)

    def test_dashboard_settings_and_progress_are_available_while_busy(self):
        import dashboard
        from types import SimpleNamespace
        from http.client import HTTPConnection
        from threading import Thread
        handler=object.__new__(dashboard.Handler);handler.reply=lambda data,status=200:(status,data)
        with patch.object(dashboard,'args',SimpleNamespace(preview=False),create=True),patch.object(dashboard,'cfg',self.config,create=True), \
             patch.object(dashboard,'studio',SimpleNamespace(root=self.bot.routing_root()),create=True),patch.object(dashboard,'bot',self.bot,create=True):
            self.assertEqual(handler.dispatch(dict(action='saveChatRouting',session='owner',settings=self.settings()))[1]['settings']['revision'],1)
            self.assertEqual(handler.dispatch(dict(action='saveChatRouting',session='owner',settings=self.settings()))[0],409)
            server=dashboard.BoundedHTTPServer(('127.0.0.1',0),dashboard.Handler)
            thread=Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                with patch.object(dashboard.Handler,'authorized',return_value=True),patch.object(dashboard.Handler,'log_message',return_value=None):
                    dashboard.assistant_lock.acquire()
                    try:
                        conn=HTTPConnection('127.0.0.1',server.server_port,timeout=5)
                        conn.request('POST','/api',json.dumps(dict(action='chatRoutingProgress',session='owner',routing_id='none')),{'X-Pi':'1'})
                        response=conn.getresponse();data=json.loads(response.read());conn.close()
                        self.assertEqual(response.status,200);self.assertIsNone(data['routing'])
                    finally: dashboard.assistant_lock.release()
            finally: server.shutdown();server.server_close();thread.join(timeout=2)


class StreamingHandoff(unittest.TestCase):
    def test_ollama_stream_stops_at_marker_without_reading_later_events(self):
        import ollama88
        with patch('ollama88.HTTPConnection') as factory:
            conn=factory.return_value;response=conn.getresponse.return_value;response.status=200
            response.readline.side_effect=[b'{"message":{"content":"Partial\\n"},"done":false}\n',b'{"message":{"content":"GROVE_HANDOFF: outside"},"done":false}\n',b'{"done":true}\n']
            with self.assertRaises(Handoff) as caught: ollama88.complete('model','q','',[],on_chunk=observe)
            self.assertEqual(caught.exception.partial,'Partial');self.assertEqual(response.readline.call_count,2)
            conn.close.assert_called_once()
            payload=json.loads(conn.request.call_args.args[2]);self.assertTrue(payload['stream'])

    def test_ollama_stream_requires_done_and_preserves_limits(self):
        import ollama88
        with patch('ollama88.HTTPConnection') as factory:
            response=factory.return_value.getresponse.return_value;response.status=200
            response.readline.side_effect=[b'{"message":{"content":"ok"},"done":true}\n']
            self.assertEqual(ollama88.complete('model','q','',[],on_chunk=observe),'ok')
            response.readline.side_effect=[b'{"message":{"content":"ok"},"done":false}\n',b'']
            with self.assertRaisesRegex(ValueError,'before completion'): ollama88.complete('model','q','',[],on_chunk=observe)
            response.readline.side_effect=[b'x'*(ollama88.MAX_RESPONSE+1)]
            with self.assertRaisesRegex(ValueError,'1 MiB'): ollama88.complete('model','q','',[],on_chunk=observe)

    def test_gguf_stream_handoff_is_framed_and_stops_generation(self):
        import gguf_worker
        seen=[]
        class Engine:
            def __call__(self,*args,**kwargs):
                self.kwargs=kwargs
                def chunks():
                    for text in ('Partial\n','GROVE_HANDOFF: outside','should not be read'):
                        seen.append(text); yield {'choices':[{'text':text}]}
                return chunks()
        engine=Engine(); request=json.dumps(dict(op='call',args=['prompt'],kwargs={'grove_handoff':True})).encode()
        output=io.BytesIO();gguf_worker.serve(engine,io.BytesIO(struct.pack('<I',len(request))+request),output)
        output.seek(0)
        frames=[]
        while header:=output.read(4): frames.append(json.loads(output.read(struct.unpack('<I',header)[0])))
        self.assertEqual(frames,[{'ready':True},{'handoff':'Partial','reason':'outside'}]);self.assertEqual(seen,['Partial\n','GROVE_HANDOFF: outside'])
        self.assertTrue(engine.kwargs['stream']);self.assertNotIn('grove_handoff',engine.kwargs)


if __name__ == '__main__': unittest.main()
