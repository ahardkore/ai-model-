import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import chat_model_setup as setup
import dashboard


class ModelSetup(unittest.TestCase):
    def response(self, data, status=200):
        result = io.BytesIO(data)
        result.status = status
        return result

    def test_pull_registers_only_after_success_and_preserves_existing(self):
        with TemporaryDirectory() as folder, patch('chat_model_setup.HTTPConnection') as factory:
            connection = factory.return_value
            connection.getresponse.return_value = self.response(b'{"status":"pulling"}\n{"status":"success"}\n')
            result = setup.pull('compact', folder)
            self.assertEqual(result['model'], 'compact')
            self.assertEqual(result['model_name'], 'Grove Chat · compact')
            factory.assert_called_once_with('127.0.0.1', 11434, timeout=60)
            sent = json.loads(connection.request.call_args.args[2])
            self.assertEqual(sent, {'model':'qwen2.5:0.5b', 'stream':True})
            cfg = {'models': {'Personal':'custom.gguf'}}
            setup.register(cfg, folder)
            self.assertEqual(cfg['models']['Grove Chat · compact'], 'ollama:qwen2.5:0.5b')
            connection.getresponse.return_value = self.response(b'{"status":"success"}\n')
            setup.pull('standard', folder)
            cfg = {'models': {'Grove Chat · compact':'admin.gguf'}}
            setup.register(cfg, folder)
            self.assertEqual(cfg['models']['Grove Chat · compact'], 'admin.gguf')
            self.assertEqual(cfg['models']['Grove Chat · standard'], 'ollama:qwen2.5:1.5b')
            self.assertEqual((Path(folder)/'chat-model.json').stat().st_mode & 0o777, 0o600)

    def test_larger_models_are_explicit_bounded_and_register_only_after_success(self):
        with TemporaryDirectory() as folder, patch('chat_model_setup.HTTPConnection') as factory:
            for key, tag in (('capable','qwen2.5:3b'),('advanced','qwen2.5:7b'),('large','qwen2.5:14b')):
                factory.return_value.getresponse.return_value = self.response(b'{"status":"success"}\n')
                result = setup.pull(key, folder)
                self.assertEqual(result['model_name'], setup.MODELS[key][0])
                self.assertEqual(json.loads(factory.return_value.request.call_args.args[2])['model'], tag)
            cfg = {'models': {}}
            setup.register(cfg, folder)
            self.assertEqual(len(cfg['models']), 3)
            for key, (name, tag) in setup.MODELS.items():
                self.assertEqual(setup.managed(name, 'ollama:'+tag), True)
                self.assertFalse(setup.managed(name, 'ollama:custom'))
            self.assertEqual(setup.MODEL_DISK['large'], 11)

    def test_optional_models_use_exact_tags_and_preserve_stock_and_admin_choices(self):
        options = {
            'dolphin3': ('Grove Chat · Dolphin 3.0 8B', 'dolphin3:8b', 6),
            'qwen25_coder_05b': ('Grove Chat · Qwen2.5-Coder 0.5B abliterated', 'huihui_ai/qwen2.5-coder-abliterate:0.5b', 1),
            'qwen25_coder_1_5b': ('Grove Chat · Qwen2.5-Coder 1.5B abliterated', 'huihui_ai/qwen2.5-coder-abliterate:1.5b', 2),
            'qwen25_coder_3b': ('Grove Chat · Qwen2.5-Coder 3B abliterated', 'huihui_ai/qwen2.5-coder-abliterate:3b', 3),
            'qwen25_coder_7b': ('Grove Chat · Qwen2.5-Coder 7B abliterated', 'huihui_ai/qwen2.5-coder-abliterate:7b', 6),
            'qwen25_coder_14b': ('Grove Chat · Qwen2.5-Coder 14B abliterated', 'huihui_ai/qwen2.5-coder-abliterate:14b', 11),
            'qwen3_coder_30b': ('Grove Chat · Qwen3-Coder 30B abliterated', 'huihui_ai/qwen3-coder-abliterated:30b', 23),
        }
        self.assertEqual(set(setup.MODELS), set(setup.MODEL_DISK))
        with TemporaryDirectory() as folder, patch('chat_model_setup.HTTPConnection') as factory:
            cfg = {'models': {}}
            setup.register(cfg, folder)
            self.assertEqual(cfg['models'], {})
            (Path(folder)/'chat-model.json').write_text(json.dumps({'models':['compact','unknown']}))
            stock_name, stock_tag = setup.MODELS['compact']
            for key, (name, tag, disk) in options.items():
                with self.subTest(key=key):
                    self.assertEqual(setup.MODELS[key], (name, tag))
                    self.assertEqual(setup.MODEL_DISK[key], disk)
                    self.assertTrue(setup.managed(name, 'ollama:'+tag))
                    self.assertFalse(setup.managed(name, 'ollama:custom'))
                    self.assertFalse(setup.managed('Custom', 'ollama:'+tag))
                    factory.return_value.getresponse.return_value = self.response(b'{"status":"success"}\n')
                    result = setup.pull(key, folder)
                    self.assertEqual(result, {'message':name+' is ready. Select it in Conversation settings.', 'model':key, 'model_name':name})
                    self.assertEqual(json.loads(factory.return_value.request.call_args.args[2]), {'model':tag, 'stream':True})
            setup.register(cfg, folder)
            self.assertEqual(cfg['models'], {stock_name:'ollama:'+stock_tag, **{name:'ollama:'+tag for name, tag, _ in options.values()}})
            self.assertEqual(set(json.loads((Path(folder)/'chat-model.json').read_text())['models']), {'compact', *options})
            admin = {'models': {options['dolphin3'][0]:'admin.gguf', 'Personal':'custom.gguf'}}
            setup.register(admin, folder)
            self.assertEqual(admin['models'][options['dolphin3'][0]], 'admin.gguf')
            self.assertEqual(admin['models']['Personal'], 'custom.gguf')

    def test_known_model_profiles_recognize_exact_aliases_and_do_not_infer_custom_models(self):
        self.assertEqual(set(setup.MODEL_PROFILES),set(setup.MODELS))
        for key, (_, tag) in setup.MODELS.items():
            with self.subTest(key=key):
                profile=setup.model_profile('ollama:'+tag)
                self.assertEqual(profile,setup.MODEL_PROFILES[key])
                self.assertIsNot(profile,setup.MODEL_PROFILES[key])
                self.assertGreater(profile['min_memory_bytes'],0)
                self.assertGreater(profile['context_tokens'],0)
        self.assertFalse(setup.model_profile('ollama:qwen2.5:0.5b')['autonomy_coding'])
        self.assertFalse(setup.model_profile('ollama:qwen2.5:1.5b')['autonomy_coding'])
        self.assertEqual(setup.model_profile('ollama:qwen2.5:3b')['coding'],'limited')
        self.assertTrue(setup.model_profile('ollama:qwen2.5:3b')['autonomy_coding'])
        self.assertEqual(setup.model_profile('ollama:dolphin3:8b')['context_tokens'],131072)
        for key in ('qwen25_coder_7b','qwen25_coder_14b','qwen3_coder_30b'):
            self.assertEqual(setup.model_profile('ollama:'+setup.MODELS[key][1])['coding'],'specialized')
        self.assertEqual(setup.model_profile('ollama:'+setup.MODELS['qwen3_coder_30b'][1])['context_tokens'],262144)
        self.assertEqual(setup.model_profile('ollama:huihui_ai/qwen2.5-coder-abliterate:0.5b')['coding'],'limited')
        self.assertFalse(setup.model_profile('ollama:huihui_ai/qwen2.5-coder-abliterate:0.5b')['autonomy_coding'])
        self.assertFalse(setup.model_profile('ollama:huihui_ai/qwen2.5-coder-abliterate:1.5b')['autonomy_coding'])
        self.assertEqual(setup.model_profile('ollama:huihui_ai/qwen2.5-coder-abliterate:3b')['coding'],'specialized')
        self.assertTrue(setup.model_profile('ollama:huihui_ai/qwen2.5-coder-abliterate:3b')['autonomy_coding'])
        for location in (None,'','custom.gguf','cluster:qwen2.5:7b','ollama:qwen2.5:7b-instruct','ollama:custom'):
            self.assertIsNone(setup.model_profile(location))

    def test_tight_tier_substitutes_tight_ram_floors_without_mutating_profiles(self):
        with patch.dict(os.environ, {'GROVE_PROFILE': 'pi5-4gb'}):
            for key, mib in (('qwen25_coder_05b', 1000), ('qwen25_coder_1_5b', 1536), ('qwen25_coder_3b', 2560)):
                with self.subTest(key=key):
                    profile = setup.model_profile('ollama:'+setup.MODELS[key][1])
                    self.assertEqual(profile['min_memory_bytes'], mib*setup.MIB)
            # Models without a tight floor keep their general floor.
            self.assertEqual(setup.model_profile('ollama:'+setup.MODELS['dolphin3'][1])['min_memory_bytes'], 8*setup.GIB)
            self.assertEqual(setup.model_profile('ollama:'+setup.MODELS['qwen25_coder_7b'][1])['min_memory_bytes'], 8*setup.GIB)
        # The registry itself is never mutated, and outside the tight
        # tier the general floor applies again.
        self.assertEqual(setup.MODEL_PROFILES['qwen25_coder_3b']['min_memory_bytes'], 4*setup.GIB)
        with patch.dict(os.environ, {'GROVE_PROFILE': ''}):
            normal = setup.model_profile('ollama:'+setup.MODELS['qwen25_coder_3b'][1])
            self.assertEqual(normal['min_memory_bytes'], 4*setup.GIB)

    def test_optional_models_start_managed_runtime_and_send_their_exact_tags(self):
        from assistant import Assistant
        with TemporaryDirectory() as folder:
            for key in ('dolphin3', 'qwen25_coder_05b', 'qwen25_coder_3b', 'qwen25_coder_7b', 'qwen25_coder_14b', 'qwen3_coder_30b'):
                name, tag = setup.MODELS[key]
                bot = Assistant({'models':{name:'ollama:'+tag}, 'profiles':{'Default':''}, 'chat_runtime_root':folder,
                                 'packs_db':str(Path(folder)/'packs.db'), 'index':False}, Path(folder)/'assistant.db')
                with self.subTest(key=key), patch('grove_ollama.ensure') as start, patch('ollama88.complete', return_value='ok') as complete, patch('memory_policy.host_memory', return_value={'MemAvailable': 1 << 20}):
                    self.assertEqual(bot.ask('hello', 'owner', name, 'Default')[1], 'ok')
                    self.assertEqual(complete.call_args.args[0], tag)
                    start.assert_called_once_with(Path(folder))
                    start.reset_mock(); complete.reset_mock()
                    self.assertEqual(bot._code_completion(name, 'ollama:'+tag, 'policy', 'prompt'), 'ok')
                    self.assertEqual(complete.call_args.args[0], tag)
                    start.assert_called_once_with(Path(folder))

    def test_failed_download_never_registers(self):
        events = [b'{"status":"pulling"}\n', b'{"error":"failed"}\n', b'not-json\n', b'x'*65537, b'{"status":"success"}']
        for event in events:
            with self.subTest(event=event[:40]), TemporaryDirectory() as folder, patch('chat_model_setup.HTTPConnection') as factory:
                factory.return_value.getresponse.return_value = self.response(event)
                with self.assertRaises(ValueError):
                    setup.pull('compact', folder)
                self.assertFalse((Path(folder)/'chat-model.json').exists())
                factory.return_value.close.assert_called_once()
        with TemporaryDirectory() as folder, patch('chat_model_setup.HTTPConnection') as factory:
            factory.return_value.request.side_effect = OSError('offline')
            with self.assertRaisesRegex(ValueError, 'local Ollama runtime'):
                setup.pull('compact', folder)
            with self.assertRaises(ValueError):
                setup.pull('../arbitrary', folder)
        with TemporaryDirectory() as folder, patch('chat_model_setup.HTTPConnection') as factory:
            (Path(folder)/'chat-model.json').write_text('{"models":["compact"]}')
            factory.return_value.getresponse.return_value = self.response(b'{"error":"failed"}\n')
            with self.assertRaisesRegex(ValueError, 'failed'):
                setup.pull('qwen3_coder_30b', folder)
            self.assertEqual(json.loads((Path(folder)/'chat-model.json').read_text()), {'models':['compact']})

    def test_pull_reports_bounded_layer_progress(self):
        with TemporaryDirectory() as folder, patch('chat_model_setup.HTTPConnection') as factory:
            factory.return_value.getresponse.return_value = self.response(
                b'{"status":"pulling","completed":3,"total":10}\n'
                b'{"status":"pulling","completed":999,"total":10}\n'
                b'{"status":"success"}\n')
            progress = Mock()
            setup.pull('compact', folder, progress)
            self.assertIn((('downloading_model', 3, 10),), progress.call_args_list)
            self.assertNotIn((('downloading_model', 999, 10),), progress.call_args_list)
            self.assertEqual(progress.call_args.args, ('registering_model',))

    def test_manual_and_auto_managed_chat_start_runtime_without_touching_custom_names(self):
        from assistant import Assistant
        with TemporaryDirectory() as folder:
            name, tag = setup.MODELS['advanced']
            config = {'models':{name:'ollama:'+tag,'Custom':'ollama:custom'},'profiles':{'Default':''},
                      'chat_runtime_root':folder,'packs_db':str(Path(folder)/'packs.db'),'index':False}
            bot = Assistant(config, Path(folder)/'assistant.db')
            with patch('grove_ollama.ensure') as start, patch('ollama88.complete',return_value='ok'), patch('memory_policy.host_memory', return_value={'MemAvailable': 1 << 20}):
                self.assertEqual(bot.ask('hello','owner',name,'Default')[1], 'ok')
                start.assert_called_once_with(Path(folder))
                start.reset_mock()
                self.assertEqual(bot.ask('hello','owner','Custom','Default')[1], 'ok')
                start.assert_not_called()
                bot._code_completion(name, 'ollama:'+tag, 'policy', 'prompt')
                start.assert_called_once_with(Path(folder))

    def test_job_progress_is_bounded_session_scoped_and_cancellable(self):
        from book_jobs import BookJobs
        with TemporaryDirectory() as folder:
            jobs = BookJobs(root=folder)
            token = 'a' * 32
            job = Path(folder)/token
            job.mkdir()
            (job/'metadata.json').write_text(json.dumps({'session':'owner', 'label':'Chat model setup'}))
            with patch.object(jobs, '_running', return_value=True):
                (job/'progress.json').write_text(json.dumps({'phase':'downloading_runtime','completed':10,'total':100,'secret':'not returned'}))
                status = jobs.get(token, 'owner')
                self.assertEqual(status['progress'], {'phase':'downloading_runtime','completed':10,'total':100})
                with self.assertRaisesRegex(ValueError, 'Unknown job'):
                    jobs.get(token, 'other')
                self.assertTrue(jobs.get(token, 'owner', cancel=True)['cancelling'])
                (job/'progress.json').write_text(json.dumps({'phase':'downloading_model','completed':11,'total':10}))
                self.assertEqual(jobs.get(token, 'owner')['progress'], {'phase':'downloading_model'})
                (job/'progress.json').write_text('{"phase":[]}' )
                self.assertNotIn('progress', jobs.get(token, 'owner'))
                (job/'progress.json').write_text('x' * 1025)
                self.assertNotIn('progress', jobs.get(token, 'owner'))

    def test_dispatcher_preview_and_config(self):
        with TemporaryDirectory() as folder:
            handler = object.__new__(dashboard.Handler)
            handler.reply = lambda payload: payload
            jobs = Mock()
            def start(session, folder, root, model):
                folder.cleanup()
                return 'job'
            jobs.start_chat_model.side_effect = start
            jobs.get.return_value = {'state':'done', 'model':'compact'}
            args = SimpleNamespace(preview=False)
            studio = SimpleNamespace(root=Path(folder))
            cfg = {'models':{}}
            with patch.object(dashboard, 'args', args, create=True), patch.object(dashboard, 'studio', studio, create=True), patch.object(dashboard, 'cfg', cfg, create=True), patch.object(dashboard, 'chat_jobs', jobs), patch('grove_ollama.ensure'):
                result = handler.dispatch({'action':'setupChatModel', 'session':'a', 'model_size':'compact'})
                self.assertEqual(result['job'], 'job')
                with self.assertRaises(ValueError):
                    handler.dispatch({'action':'setupChatModel', 'session':'a', 'model_size':['invalid']})
                (Path(folder)/'chat-model.json').write_text('{"models":["compact"]}')
                handler.dispatch({'action':'chatModelJob', 'session':'a', 'job':'job'})
                self.assertIn('Grove Chat · compact', cfg['models'])
                with patch.object(dashboard, 'bot', SimpleNamespace(draft_writing=lambda *args:'Text'), create=True), patch('grove_ollama.ensure') as start_runtime:
                    result = handler.dispatch({'action':'writePassage', 'session':'a', 'model':'Grove Chat · compact', 'instruction':'write', 'notes':'', 'excerpt':''})
                    self.assertEqual(result['passage'], 'Text')
                    start_runtime.assert_called_once_with(studio.root)
                args.preview = True
                with self.assertRaisesRegex(ValueError, 'disabled'):
                    handler.dispatch({'action':'setupChatModel', 'session':'a', 'model_size':'compact'})
                with self.assertRaisesRegex(ValueError, 'disabled'):
                    handler.dispatch({'action':'chatModelJob', 'session':'a', 'job':'job'})


if __name__ == '__main__':
    unittest.main()
