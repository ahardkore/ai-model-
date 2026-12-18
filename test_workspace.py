import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from assistant import Assistant
from diagnostics import calibrate, save_config
from memory import history
from workspace import project, context


class Projects(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/'db'

    def request(self, action='project', session='a', **kwargs):
        return project(self.path,session,dict(action=action,**kwargs))

    def test_ranked_context(self):
        history(self.path,'a',append=('solar battery','24 volts'))
        for i in range(8):
            history(self.path,'a',append=(str(i),'unrelated'))
        self.request('saveEntry',table='preferences',title='Units',body='metric')
        self.assertEqual(context(self.path,'a','solar battery'),('units: metric',[('solar battery','24 volts')]))
        self.assertEqual(context(self.path,'b','solar'),('',[]))
        bot = Assistant({'profiles':{'Default':''}},self.path)
        self.assertIn('24 volts',bot.ask('/history solar','a','Local tools','Default')[1])
        history(self.path,'a',clear=True)
        self.assertEqual(context(self.path,'a','solar'),('',[]))

    def test_tasks(self):
        task = self.request('addTask',body='check sensor',due='2027-05-12T15:00')['tasks'][0]
        self.request('toggleTask','b',id=task[0])
        self.assertFalse(self.request()['tasks'][0][-1])
        self.assertTrue(self.request('toggleTask',id=task[0])['tasks'][0][-1])
        self.assertFalse(self.request('toggleTask',id=task[0])['tasks'][0][-1])

    def test_roundtrip(self):
        self.request('addTask',body='demo')
        self.request('saveEntry',table='facts',title='Project',body='Finch')
        history(self.path,'a',append=('q','a'))
        data = json.loads(json.dumps(self.request('backup')))
        restored = self.request('restore','b',data=data)
        self.assertEqual(restored['results'][0][1:],('q','a'))
        self.assertEqual(restored['entries']['facts'],[('project','Finch')])
        with self.assertRaises(ValueError):
            self.request('restore','b',data=data)
        data['work'] = [['invalid']]
        with self.assertRaises(ValueError):
            self.request('restore','c',data=data)
        self.assertEqual(self.request(session='c')['results'],[])

    def test_diagnostics(self):
        with patch('builtins.input'),patch('diagnostics.subprocess.check_output',side_effect=[bytes(6400),b'\x00\x04'*3200]):
            self.assertEqual(calibrate()['suggested_threshold'],256)
        save_config(self.path,dict(models={},profiles={'Default':''}))
        with self.assertRaises(ValueError):
            save_config(self.path,{})
        self.assertIn('Default',self.path.read_text())
