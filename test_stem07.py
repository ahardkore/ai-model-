import math
import tempfile
from pathlib import Path
import unittest
from assistant import Assistant
import stem07
try:
    import sympy,pint,periodictable,numpy
except ImportError:
    sympy=None


@unittest.skipUnless(sympy,'Install optional STEM dependencies')
class Science(unittest.TestCase):
    def test_formulas(self):
        import stem_lab
        result=stem_lab.run()
        self.assertEqual(result['correct'],79,[r for r in result['cases'] if not r['correct']])

    def test_chem(self):
        from science07 import calculate
        self.assertEqual(calculate('balance H2 + O2 -> H2O'),'2 H2 + O2 → 2 H2O (atom counts verified)')
        self.assertIn('4 Fe + 3 O2 → 2 Fe2O3',calculate('balance Fe + O2 -> Fe2O3'))
        self.assertIn('atomic number 26',calculate('element Fe'))
        with self.assertRaises(ValueError):
            calculate('balance Na -> K')
        self.assertIn('alveoli',calculate('bio lungs'))

    def test_dimensions(self):
        from science07 import calculate,convert
        with self.assertRaises(pint.DimensionalityError):
            convert('2 s to kg')
        with self.assertRaises(pint.DimensionalityError):
            calculate('force 3 kg,5 m')
        with self.assertRaises(ValueError):
            calculate('heat 1,10,30 degC')
        self.assertIn('[mass]',calculate('dimensions N'))

    def test_symbolic(self):
        from math07 import calculate
        for bad in ['open("test")','x.__class__','1/0','10**100000','[x]']:
            with self.assertRaises(ValueError):
                calculate(bad)
        self.assertIn('No two-sided',calculate('limit 1/x,0'))
        self.assertTrue(calculate('root cos(x)-x,1').startswith('0.739085'))

    def test_words(self):
        import word07
        self.assertEqual(word07.parse('A 25% share of $2,000')[0],[.25,2000])
        self.assertIsNone(word07.predict('just words'))
        self.assertEqual(len(word07.programs([1,2,3])),108)
        self.assertIn('Inferred calculation',stem07.dispatch(('word','A bag contains 7 red and 2 blue balls. How many balls?')))

    def test_assistant(self):
        with tempfile.TemporaryDirectory() as tmp:
            bot=Assistant(dict(profiles={'Default':''},index=False),Path(tmp)/'s.db')
            def ask(q):
                return bot.ask(q,'demo','Local tools','Default')[1]
            self.assertEqual(ask('I have three batteries rated at 12 volts each. They are connected in series. What is the total voltage?'),'36 V')
            self.assertIn('20 N',ask('What is the force on a 10 kg mass accelerating at 2 m/s²?'))
            self.assertEqual(ask('What is 18% of 250?'),'45')
            self.assertIn('verified',ask('/math solve x^2-4=0'))
            self.assertEqual(ask('Convert 2 hours to seconds'),'7200 seconds')
            self.assertEqual(ask('I have 8 boxes of 3 pens each. I sell 4. How many pens remain?'),'20')
            self.assertEqual(ask('/calc 1+2'),'3')
