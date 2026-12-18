import hashlib
import json
from pathlib import Path
import unittest
from bench1000 import cases
from curriculum import prompt_key
from curriculum_v4 import dataset
from reasoning import resolve
from score04 import grade


class Test04(unittest.TestCase):
    def test_fixture(self):
        frozen=[json.loads(line) for line in Path('benchmark1000.jsonl').read_text().splitlines()]
        self.assertEqual(cases(),frozen)
        keys={c['prompt'].casefold() for c in frozen}
        self.assertEqual(len(keys),1000)
        for rows in dataset():
            for row in rows:
                self.assertNotIn(prompt_key(row)[-1].casefold(),keys)

    def test_release(self):
        for entry in json.loads(Path('releases/v0.4/manifest.json').read_text()):
            data=(Path('models')/entry['file']).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(),entry['sha256'])

    def test_routing(self):
        for prompt,answer in [('Solve -4x - 2 = 6','-2'),('What is the capital of Japan?','Tokyo'),
                              ('3 identical 1.5 V cells in series. Total voltage?','4.5 V'),
                              ('Python: evaluate -7 // 2','-4'),('Is 12 divisible by 3?','yes'),
                              ('Rover worked for 1 hour. Jet worked for 2 hours. How long did Jet work?','2 hours'),
                              ('Log: current 5 mA. How many mA?','5')]:
            self.assertEqual(resolve(prompt,[])[1],answer)
        for prompt in ('Python: evaluate 2 // 0','Solve 0x + 1 = 2','Is 12 divisible by 0?',
                       'Next: 1, 2, 6','A ran for 5 days. A ran for 4 days. How long did A run?'):
            self.assertIsNone(resolve(prompt,[]))

    def test_scoring(self):
        case=dict(category='electronics',accept=['32 V'])
        self.assertEqual(grade(case,'32 volts.'),'correct')
        self.assertEqual(grade(case,'32'),'missing_unit')
        self.assertEqual(grade(case,'32 watts'),'miss')
        self.assertEqual(grade(dict(category='instructions',accept=['cat']),'CAT'),'miss')

    @unittest.skipUnless(Path('grove').exists(),'requires native runtime')
    def test_q4(self):
        from worker import Worker
        engine=Worker('models/Grove-Lite-Q4-v0.4.grove',16)
        try:
            self.assertTrue(engine.chat)
            self.assertEqual(engine.generate('Hello',16),'HelloHello!')
        finally:
            engine.close()
