"""Textbook uncertainty formulas, units, statistical assumptions and safe bounds."""
import math
import unittest
from stem_measurements import calculate, measurement

class STEMMeasurements(unittest.TestCase):
    def test_add_and_subtract_convert_units(self):
        for operation,expected in [('add',.12),('subtract',.08)]:
            result=calculate('uncertainty '+operation+' 10 +/- 0.2 cm, 20 +/- 1 mm')
            self.assertAlmostEqual(float(result.split()[0]),expected)
            self.assertAlmostEqual(float(result.split()[2]),math.hypot(.002,.001),places=10)
            self.assertIn('Independent',result)
    def test_multiplication_handles_zero_without_relative_division(self):
        result=calculate('uncertainty multiply 0 +/- 0.1 m, 3 +/- 0.2 m')
        self.assertEqual(float(result.split()[0]),0)
        self.assertAlmostEqual(float(result.split()[2]),.3)
        self.assertIn('meter ** 2',result)
    def test_quotient_formula_and_near_zero_warning(self):
        result=calculate('uncertainty divide 10 +/- 0.2 m, 2 +/- 0.1 s')
        self.assertEqual(float(result.split()[0]),5)
        self.assertAlmostEqual(float(result.split()[2]),math.hypot(.1,.25),places=9)
        self.assertNotIn('Warning:',result)
        self.assertIn('Warning:',calculate('uncertainty divide 1 +/- 0.1 m, 0.1 +/- 0.1 s'))
        with self.assertRaises(ValueError): calculate('uncertainty divide 1 +/- 0 m, 0 +/- 0 s')
    def test_sample_statistics_mixed_units(self):
        result=calculate('sample 1 m, 110 cm, 0.9 m')
        self.assertIn('Mean = 1 meter',result)
        self.assertIn('Sample standard deviation (n-1) = 0.1 meter',result)
        self.assertIn('Standard error of mean = 0.05773502692 meter',result)
        self.assertIn('systematic error',result)
    def test_dimensional_checks_not_formula_proofs(self):
        self.assertTrue(calculate('checkunit N -> kg*m/s^2').startswith('Compatible'))
        self.assertTrue(calculate('checkunit J -> kg*m/s').startswith('Incompatible'))
        self.assertIn('alone does not verify',calculate('checkunit cm -> m'))
    def test_rejects_invalid_units_offsets_and_unbounded_input(self):
        import pint
        for value in ('uncertainty add 1 +/- -1 m, 2 +/- 0 m',
                      'uncertainty add 1 +/- 0 m, 2 +/- 0 s',
                      'uncertainty add 1 +/- 0 degC, 2 +/- 0 degC',
                      'sample 1 m','sample '+','.join(['1 m']*201),
                      'sample 1 m, 1 s','checkunit __import__(os) -> m','x'*8001,
                      'uncertainty multiply 1e308 +/- 1 m, 1e308 +/- 1 m'):
            with self.subTest(value=value[:100]),self.assertRaises((ValueError,pint.errors.PintError)):
                calculate(value)
    def test_scientific_notation_and_unicode_uncertainty(self):
        value,error=measurement('2e-3 ± 1e-4 m')
        self.assertAlmostEqual(value.magnitude,.002)
        self.assertAlmostEqual(error.magnitude,.0001)
        self.assertIn('kelvin',calculate('uncertainty add 270 +/- 1 K, 2 +/- 0.1 K'))
    def test_science_and_assistant_dispatch_no_model(self):
        import science07, stem07
        self.assertIn('Sample standard deviation',science07.calculate('sample 1 m, 2 m'))
        result=stem07.dispatch(stem07.translate('/science uncertainty add 1 +/- 0 m, 2 +/- 0 m'))
        self.assertTrue(result.startswith('3 +/- 0 meter'))
        self.assertIn('Check the formula',stem07.dispatch(('science','sample 1 m, 2 s')))
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from unittest.mock import patch
        from assistant import Assistant
        with TemporaryDirectory() as directory:
            bot=Assistant(dict(models={},profiles={'Default':''}),Path(directory)/'session.db')
            with patch.object(bot,'load_engine') as load:
                route,result=bot.ask('/science uncertainty add 1 +/- 0 m, 2 +/- 0 m','owner','Local tools','Default')
            load.assert_not_called()
            self.assertTrue(result.startswith('3 +/- 0 meter'))
