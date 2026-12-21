import io
import json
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
