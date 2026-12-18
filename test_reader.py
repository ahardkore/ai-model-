from pathlib import Path
import tempfile
import unittest
from assistant import Assistant
from memory import history
from reader import study,answer,examples,command,fit


class Reading(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db=Path(temp.name)/'reader.db'
        self.text=Path('reading_example.txt').read_text()
        study(self.db,'a',self.text,'manual')

    def test_evidence(self):
        for q,expected in [('Who constructed Solis?','Mira'),('When was Solis built?','2018'),
                           ('Where is Solis?','Bergen'),('Why did the pump stop?','the tank was full'),
                           ('What does Solis use?','wind power'),('How long did the pump run?','14 minutes'),
                           ('Where is the project Mira built?','Bergen')]:
            self.assertTrue(answer(self.db,'a',q).startswith(expected+' [manual]'),q)
        self.assertIsNone(answer(self.db,'a','Where is the pump?'))
        self.assertIsNone(answer(self.db,'b','Who built Solis?'))

    def test_incremental(self):
        before=list(examples(self.db,'a'))
        self.assertTrue(before)
        self.assertNotEqual(fit([]),fit([[['Who built Solis?'],'Mira','Mira built Solis.']]))
        study(self.db,'a',self.text)
        self.assertEqual(before,list(examples(self.db,'a')))
        study(self.db,'a','Solis is located in Oslo.','revision')
        result=answer(self.db,'a','Where is Solis?')
        self.assertIn('Oslo',result)
        self.assertIn('Bergen',result)
        for r in examples(self.db,'a'):
            self.assertIn(r['assistant'],r['evidence'])
        history(self.db,'a',clear=True)
        self.assertEqual(list(examples(self.db,'a')),[])

    def test_routing(self):
        bot=Assistant(dict(profiles={'Default':''},index=False),self.db)
        def ask(q):
            return bot.ask(q,'b','Local tools','Default')
        ask('/study '+self.text)
        self.assertEqual(ask('Who built Solis?')[0],'Reader')
        self.assertIn('Related evidence',ask('/ask What color is Solis?')[1])
        ask('/teach Who built Solis? = Ana')
        self.assertEqual(ask('Who built Solis?')[1],'Ana')
        ask('/unlearn')
        self.assertEqual(ask('/readings')[1],'No readings yet.')
