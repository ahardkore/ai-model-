"""Low-I/O checkpointing, metadata caching and explicit model release."""
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock, Thread
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from assistant import Assistant
from model_lifecycle import idle_seconds, release_if_idle, start_reaper
from studio import Studio
from worker import Worker


class LowIo(unittest.TestCase):
    def setUp(self):
        self.folder=TemporaryDirectory();self.addCleanup(self.folder.cleanup)
        self.root=Path(self.folder.name)

    def test_checkpoints_are_independent_of_validation_interval_and_numerics(self):
        import numpy as np
        from tiny import train
        actual=np.savez
        options=dict(text='abc cab abc cab',steps=6,width=8,heads=2,context=4,eval_every=1)
        with redirect_stdout(StringIO()),patch('tiny.np.savez',wraps=actual) as writes:
            sparse=train(**options,checkpoint=self.root/'sparse.npz',checkpoint_every=3)
        self.assertEqual([call.kwargs['step'] for call in writes.call_args_list],[3,6])
        with redirect_stdout(StringIO()),patch('tiny.np.savez',wraps=actual) as writes:
            frequent=train(**options,checkpoint=self.root/'frequent.npz',checkpoint_every=1)
        self.assertEqual(len(writes.call_args_list),6)
        for name in sparse:
            np.testing.assert_array_equal(sparse[name],frequent[name])
        with redirect_stdout(StringIO()),patch('tiny.np.savez',wraps=actual) as writes:
            train(**options,checkpoint=self.root/'final.npz',checkpoint_every=0)
        self.assertEqual([call.kwargs['step'] for call in writes.call_args_list],[6])

    def test_early_stop_always_checkpoints_actual_last_step(self):
        import numpy as np
        from tiny import train
        state=self.root/'state.npz';actual=np.savez
        with redirect_stdout(StringIO()),patch('tiny.evaluate',side_effect=[1.,2.,3.]),patch('tiny.np.savez',wraps=actual) as writes:
            train('abc cab abc cab',20,width=8,heads=2,context=4,checkpoint=state,
                  checkpoint_every=0,eval_every=2,patience=2,validation='abc abc')
        self.assertEqual([call.kwargs['step'] for call in writes.call_args_list],[4])
        with np.load(state,allow_pickle=False) as saved:
            self.assertEqual(int(saved['step']),4)
        with redirect_stdout(StringIO()):
            train('abc cab abc cab',1,width=8,heads=2,context=4,checkpoint=state,
                  resume=True,checkpoint_every=0,eval_every=2,patience=2,validation='abc abc')
        with np.load(state,allow_pickle=False) as saved:
            self.assertEqual(int(saved['step']),5)

    def test_studio_forwards_checkpoint_interval_and_records_policy(self):
        studio=Studio(self.root,dict(models={},profiles={}))
        with patch('studio.subprocess.Popen') as launch:
            studio.action(dict(action='train',steps=10,width=8,heads=2,layers=1,context=4,merges=0,
                               content='abc abc abc',checkpoint_every=0))
        command=launch.call_args.args[0]
        self.assertEqual(command[command.index('--checkpoint-every')+1],'0')
        self.assertEqual(studio.metadata['checkpoint_every'],0)

    def test_unchanged_status_avoids_rescanning_and_detects_new_version(self):
        studio=Studio(self.root,dict(models={},profiles={}))
        actual=Path.glob;patterns=[]
        def glob(path,pattern):
            if path==self.root:patterns.append(pattern)
            return actual(path,pattern)
        with patch('pathlib.Path.glob',glob):
            first=studio.status();second=studio.status()
            self.assertEqual(first['versions'],second['versions'])
            self.assertEqual(patterns.count('Run-*.done'),1)
            self.assertEqual(patterns.count('Run-*.npz'),1)
            (self.root/'Run-123.npz').write_bytes(b'inventory only')
            self.assertIn('Run-123',studio.status()['versions'])
            self.assertEqual(patterns.count('Run-*.npz'),2)

    def test_lineage_cache_is_detached_and_refreshes_on_atomic_replace(self):
        path=self.root/'lineage.json';path.write_text('{"Run-1":{"steps":5}}')
        studio=Studio(self.root,dict(models={},profiles={}))
        actual=Path.read_text;reads=[]
        def read(path,*args,**kwargs):
            if path==studio.lineage:reads.append(path)
            return actual(path,*args,**kwargs)
        with patch('pathlib.Path.read_text',read):
            result=studio.records();result['Run-1']['steps']=999
            self.assertEqual(studio.records()['Run-1']['steps'],5)
            self.assertEqual(len(reads),1)
            replacement=self.root/'new.json';replacement.write_text('{"Run-1":{"steps":6}}');replacement.replace(path)
            self.assertEqual(studio.records()['Run-1']['steps'],6)
            self.assertEqual(len(reads),2)

    def test_idle_release_never_runs_while_request_lock_is_held(self):
        bot=Assistant(dict(models={},profiles={}),self.root/'db')
        engine=Mock(spec=Worker);bot.engine=engine;bot.loaded='Local';bot._engine_used=10
        lock=Lock()
        with patch('assistant.monotonic',return_value=100):
            self.assertFalse(release_if_idle(bot,lock,120))
            lock.acquire()
            try:self.assertFalse(release_if_idle(bot,lock,60))
            finally:lock.release()
            engine.close.assert_not_called()
            self.assertTrue(release_if_idle(bot,lock,60))
        engine.close.assert_called_once();self.assertIsNone(bot.engine);self.assertIsNone(bot.loaded)
        with patch('model_lifecycle.threading.Thread') as spawn:
            event=start_reaper(bot,lock,0);event.set();spawn.assert_not_called()

    def test_touch_defers_idle_release_and_invalid_configuration_disables_it(self):
        bot=Assistant(dict(models={},profiles={}),self.root/'db');engine=Mock(spec=Worker)
        bot.engine=engine;bot.loaded='Local';bot._engine_used=0
        with patch('assistant.monotonic',return_value=200):bot.touch_engine()
        with patch('assistant.monotonic',return_value=220):
            self.assertFalse(bot.release_idle_engine(60))
        engine.close.assert_not_called()
        for value,expected in [('0',0),('60',60),('-1',0),('999999',0),('bad',0)]:
            with patch.dict(os.environ,{'GROVE_MODEL_IDLE_SECONDS':value}):self.assertEqual(idle_seconds(),expected)

    def test_ollama_keep_alive_is_explicit_validated_and_optional(self):
        import ollama88
        for value,expected in [(None,None),('',None),('0',0),('60',60),('90s',90),('1m',60),('5m',300),('1h',3600),('2m30s',150)]:
            with patch.dict(os.environ,{},clear=True),patch('ollama88.HTTPConnection') as factory:
                if value is not None:os.environ['GROVE_OLLAMA_KEEP_ALIVE']=value
                response=factory.return_value.getresponse.return_value;response.status=200
                response.readline.return_value=b'{"message":{"content":"answer"},"done":true}\n'
                self.assertEqual(ollama88.complete('model','question','',[]),'answer')
                payload=json.loads(factory.return_value.request.call_args.args[2])
                if expected is None:self.assertNotIn('keep_alive',payload)
                else:self.assertEqual(payload['keep_alive'],expected)
        for invalid in ('-1','86401','bad','5x','1.5m','25h'):
            with patch.dict(os.environ,{'GROVE_OLLAMA_KEEP_ALIVE':invalid}),patch('ollama88.HTTPConnection') as factory:
                with self.assertRaisesRegex(ValueError,'GROVE_OLLAMA_KEEP_ALIVE'):
                    ollama88.complete('model','question','',[])
                factory.assert_not_called()

    def test_http_release_is_serialized_and_blocked_in_preview(self):
        import dashboard
        from http.client import HTTPConnection
        server=dashboard.BoundedHTTPServer(('127.0.0.1',0),dashboard.Handler)
        Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        bot=SimpleNamespace(release_engine=Mock())
        def post(preview=False):
            conn=HTTPConnection('127.0.0.1',server.server_port,timeout=5)
            with patch.object(dashboard,'args',SimpleNamespace(preview=preview),create=True),patch.object(dashboard,'bot',bot,create=True),patch.object(dashboard.Handler,'authorized',return_value=True),patch('devices.release_speech_model'):
                conn.request('POST','/api',json.dumps(dict(action='releaseModel',session='a')),{'X-Pi':'1'})
                response=conn.getresponse();result=response.status,json.loads(response.read())
            conn.close();return result
        dashboard.assistant_lock.acquire()
        try:self.assertEqual(post()[0],503)
        finally:dashboard.assistant_lock.release()
        status,result=post();self.assertEqual(status,200);self.assertIn('No model files',result['message'])
        bot.release_engine.assert_called_once()
        self.assertEqual(post(preview=True)[0],400)
        bot.release_engine.assert_called_once()
