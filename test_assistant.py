import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch, MagicMock
from assistant import Assistant


class Routing(unittest.TestCase):
    def test_routes(self):
        with TemporaryDirectory() as folder:
            config = dict(profiles={'Default':''}, knowledge={'topic':'answer'})
            bot = Assistant(config, Path(folder)/'chat.db')
            def ask(text):
                return bot.ask(text, 'test', 'Local tools', 'Default')
            self.assertEqual(ask('topic')[1], 'answer')
            self.assertEqual(ask('recall')[1], 'topic')
            self.assertIn('classified only', ask('lights on')[1])
            with self.assertRaises(ValueError):
                ask('camera')
            gpio = MagicMock()
            config['led_pin'] = 17
            with patch.dict('sys.modules', gpiozero=gpio):
                ask('turn on the lights')
                gpio.LED.assert_not_called()
                ask('lights on')
                gpio.LED.assert_called_once_with(17)


class LongWriting(unittest.TestCase):
    def test_bounded_ollama_passages_and_validation(self):
        with TemporaryDirectory() as folder:
            bot = Assistant({'models': {'chat': 'ollama:local', 'tiny': 'tiny.npz'}}, Path(folder)/'chat.db')
            with patch('ollama88.complete', return_value='A new paragraph.') as model:
                self.assertEqual(bot.draft_writing('chat', 'Open chapter one', 'Mira is a pilot', 'She waited.'), 'A new paragraph.')
                args, kwargs = model.call_args
                self.assertEqual(kwargs['max_tokens'], 512)
                self.assertIn('Mira is a pilot', args[1])
                self.assertIn('She waited.', args[1])
                self.assertEqual(args[3], [])
                for values in (('tiny','ok','',''), ('missing','ok','',''), ('chat','','',''),
                               ('chat','x'*301,'',''), ('chat','ok','x'*501,''),
                               ('chat','ok','','é'*501)):
                    with self.subTest(values=values), self.assertRaises(ValueError):
                        bot.draft_writing(*values)
                self.assertEqual(model.call_count, 1)
            with patch('ollama88.complete', return_value='x'*16001), self.assertRaisesRegex(ValueError, '16 KiB'):
                bot.draft_writing('chat', 'write', '', '')
            with patch('ollama88.complete', return_value='  '), self.assertRaisesRegex(ValueError, 'no writing'):
                bot.draft_writing('chat', 'write', '', '')

    def test_gguf_context_limit_and_completion(self):
        with TemporaryDirectory() as folder:
            bot = Assistant({'models': {'chat': 'local.gguf'}}, Path(folder)/'chat.db')
            from unittest.mock import Mock
            engine = Mock()
            engine.create_chat_completion.return_value = {'choices':[{'message':{'content':'Words.'}}]}
            with patch.object(bot, 'load_engine', side_effect=lambda model: setattr(bot, 'engine', engine)):
                self.assertEqual(bot.draft_writing('chat', 'Write', '', 'Start'), 'Words.')
                self.assertEqual(engine.create_chat_completion.call_args.kwargs['max_tokens'], 256)
                with self.assertRaisesRegex(ValueError, '600 UTF-8 bytes'):
                    bot.draft_writing('chat', 'write', 'n'*500, 'e'*100)
                self.assertEqual(engine.create_chat_completion.call_count, 1)
