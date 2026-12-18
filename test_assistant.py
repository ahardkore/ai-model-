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
