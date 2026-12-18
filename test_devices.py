import sys
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock
import pi_ai


class Devices(unittest.TestCase):
    def test_camera(self):
        with patch.object(sys, 'argv', ['pi_ai','camera','--model','test','--speak']), \
             patch('devices.subprocess.run') as run, patch('pi_ai.vision', return_value='cat') as vision:
            pi_ai.main()
            path = vision.call_args.args[0]
            self.assertEqual(run.call_args_list[0].args[0][-1], str(path))
            self.assertFalse(Path(path).parent.exists())
            self.assertEqual(run.call_args.kwargs['input'], 'cat')

    def test_voice(self):
        vosk = MagicMock()
        vosk.KaldiRecognizer.return_value.FinalResult.return_value = '{"text":"lights on"}'
        with patch.dict(sys.modules, vosk=vosk), patch('devices.subprocess.check_output', return_value=b'audio'), \
             patch.object(sys, 'argv', ['pi_ai','command','--listen','model','--speak']), patch('devices.speak') as speak:
            pi_ai.main()
            speak.assert_called_once_with('lights_on')
