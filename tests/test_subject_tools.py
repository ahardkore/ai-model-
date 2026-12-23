"""Educational subject examples, physical constraints and no-execution checks."""
import unittest
from subject_tools import CATALOG, calculate

class Subjects(unittest.TestCase):
    def test_catalog_examples_all_calculate(self):
        for subject,entries in CATALOG.items():
            for command,spec in entries.items():
                with self.subTest(subject=subject,command=command):
                    self.assertTrue(calculate(subject,command+' '+', '.join(field['example'] for field in spec['fields'])))
    def test_mechanical_known_values(self):
        self.assertIn('5 N*m',calculate('mechanical','torque 20 N, 0.25 m'))
        self.assertIn('40 N',calculate('mechanical','lever 100 N, 0.2 m, 0.5 m'))
        spring=calculate('mechanical','spring 100 N/m, 20 mm')
        self.assertIn('2 N',spring);self.assertIn('0.02 J',spring)
        gear=calculate('mechanical','gear 20, 60, 120 rpm, 1 N*m, 90 %')
        self.assertIn('40 rpm',gear); self.assertIn('2.7 N*m',gear)
        self.assertIn('62.83185307 W',calculate('mechanical','shaft 2 N*m, 300 rpm'))
    def test_chemistry_percentages_and_excess_yield(self):
        self.assertIn('Mass percentage = 5 %',calculate('chemistry','masspercent 5000 mg, 100 g'))
        self.assertIn('Percent yield = 80 %',calculate('chemistry','yield 8 g, 10 g'))
        self.assertIn('Above 100%',calculate('chemistry','yield 12 g, 10 g'))
    def test_biology_unknown_bases_and_magnification(self):
        result=calculate('biology','dna ACGTN')
        self.assertIn('GC among known A/C/G/T bases = 50 %',result)
        self.assertIn('40 to 60 %',result)
        self.assertIn('NACGT',result)
        self.assertIn('undefined',calculate('biology','dna NNN'))
        self.assertIn('2000 x',calculate('biology','magnification 20 mm, 10 um'))
    def test_programming_static_findings_and_no_execution(self):
        from unittest.mock import patch
        with patch('builtins.exec') as execute:
            result=calculate('programming','inspect import os\nos.remove("do-not-run")')
            execute.assert_not_called()
        self.assertIn('NOT executed',result)
        self.assertIn('syntax error',calculate('programming','inspect def broken(:'))
        result=calculate('programming','inspect def f(items=[]):\n try: return eval("1")\n except: pass')
        self.assertIn('mutable default',result);self.assertIn('bare except',result);self.assertIn('dynamic code',result)
        self.assertIn('shell=True',calculate('programming','inspect f(shell=True)'))
    def test_invalid_inputs_and_bounds(self):
        import pint
        for subject,text in [('mechanical','gear 0, 2, 1 rpm, 1 N*m, 90 %'),('mechanical','gear 2, 3, 1 rpm, 1 N*m, 101 %'),('mechanical','lever 1 N, 1 m, 0 m'),('mechanical','torque 1 kg, 1 m'),('chemistry','masspercent 20 g, 10 g'),('chemistry','yield 1 g, 0 g'),('biology','dna AUG'),('biology','dna '+'A'*4001),('biology','magnification 1 m, 0 m'),('programming','inspect '+'x'*6001)]:
            with self.subTest(subject=subject,text=text[:100]),self.assertRaises((ValueError,pint.errors.PintError)):
                calculate(subject,text)
    def test_existing_stem_dispatch(self):
        from stem07 import dispatch
        self.assertIn('5 N*m',dispatch(('science','mechanical torque 20 N, 0.25 m')))
        self.assertIn('Check the formula',dispatch(('science','chemistry masspercent 2 g, 1 g')))
