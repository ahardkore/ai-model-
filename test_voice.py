import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from assistant import Assistant
from natural import route
from voice_service import Speech, Wake


class Voice(unittest.TestCase):
    def test_activity(self):
        speech = Speech(300)
        quiet = bytes(640)
        loud = b'\x00\x04'*320
        for _ in range(100):
            self.assertIsNone(speech.feed(quiet))
        speech.feed(loud)
        for _ in range(34):
            self.assertIsNone(speech.feed(quiet))
        self.assertIn(loud,speech.feed(quiet))
        wake = Wake('hey grove')
        self.assertIsNone(wake.accept('ignored',1))
        self.assertIsNone(wake.accept('hey grove',2))
        self.assertEqual(wake.accept('list tasks',3),'list tasks')
        self.assertIsNone(wake.accept('list tasks',4))
        self.assertEqual(wake.accept('hey grove show device information',5),'show device information')

    def test_natural(self):
        with TemporaryDirectory() as folder:
            bot = Assistant(dict(profiles={'Default':''},aliases={'my list':'/tasks'}),Path(folder)/'chat.db')
            def ask(text):
                return bot.ask(text,'s','Local tools','Default')[1]
            self.assertEqual(ask('What is 256 multiplied by 14?'),'3584')
            self.assertEqual(ask('calculate seven times five and list tasks'),'35\nNothing pending.')
            ask('remember that my fan uses GPIO 17')
            self.assertEqual(ask('What does my fan use?'),'GPIO 17')
            ask('plan to buy parts then build')
            self.assertIn('build',ask('my list'))
            ask('remind me to check battery')
            self.assertIn('12:00',ask('tomorrow at noon'))
            self.assertIn('check battery',ask('list reminders'))

    def test_relative(self):
        now = datetime(2026,12,31,23,55)
        cases = [('in ten minutes','2027-01-01 00:05'),('tomorrow at noon','2027-01-01 12:00'),('at 3pm','2027-01-01 15:00')]
        for phrase, stamp in cases:
            cmds,_ = route('Remind me '+phrase+' to test',[],{},now)
            self.assertEqual(cmds,['/remind '+stamp+' test'])
