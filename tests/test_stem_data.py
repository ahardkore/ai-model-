"""Lab data fitting and independent inverse-variance weighting."""
import math
import unittest
from stem_measurements import calculate

class STEMData(unittest.TestCase):
    def number(self,text,label):
        return float(text.split(label+' = ',1)[1].split()[0])
    def test_fit_exact_line_mixed_units(self):
        result=calculate('fit 0 s:100 cm, 1000 ms:3 m, 2 s:500 cm')
        self.assertIn('Slope = 200 centimeter / second',result)
        self.assertIn('Intercept = 100 centimeter',result)
        self.assertIn('R^2 = 1',result)
        self.assertIn('negligible x uncertainty',result)
    def test_fit_known_noisy_line(self):
        result=calculate('fit 0 s:1 m, 1 s:2 m, 2 s:4 m')
        self.assertAlmostEqual(self.number(result,'Slope'),1.5)
        self.assertAlmostEqual(self.number(result,'Intercept'),5/6,places=9)
        self.assertAlmostEqual(self.number(result,'Residual RMSE (divisor n)'),math.sqrt(1/18),places=9)
        self.assertAlmostEqual(self.number(result,'R^2'),27/28,places=9)
    def test_constant_y_not_claimed_perfect_explanation(self):
        result=calculate('fit 0 s:2 m, 1 s:2 m, 2 s:2 m')
        self.assertIn('R^2 = undefined',result)
        self.assertIn('Slope = 0',result)
    def test_negative_slope_and_large_x_offset(self):
        result=calculate('fit 1000000000 s:6 m, 1000000001 s:4 m, 1000000002 s:2 m')
        self.assertIn('Slope = -2',result)
        self.assertIn('Residual RMSE (divisor n) = 0',result)
    def test_weighted_mean_matches_formula(self):
        result=calculate('weighted 10 +/- 1 cm, 120 +/- 20 mm')
        self.assertIn('= 10.4 +/- 0.894427191 centimeter',result)
        self.assertIn('Reduced chi-square (n-1) = 0.8',result)
        self.assertIn('known standard uncertainties',result)
    def test_equal_uncertainties(self):
        result=calculate('weighted 10 +/- 2 m, 12 +/- 2 m')
        self.assertIn('= 11 +/- 1.414213562 meter',result)
    def test_invalid_inputs(self):
        import pint
        invalid=['fit 0 s:1 m, 0 s:2 m, 0 s:3 m','fit 1 s:1 m, 2 s:2 m',
                 'fit 1 s:1 m, 2 kg:2 m, 3 s:3 m','fit 1 s:1 m, 2 s:2 kg, 3 s:3 m',
                 'weighted 1 +/- 0 m, 2 +/- 1 m','weighted 1 +/- 1 m, 2 +/- 1 s',
                 'weighted 1 +/- 1 degC, 2 +/- 1 degC',
                 'fit '+','.join(['1 s:2 m']*201),'weighted '+','.join(['1 +/- 1 m']*201)]
        for text in invalid:
            with self.subTest(text=text[:100]),self.assertRaises((ValueError,pint.errors.PintError)):
                calculate(text)
    def test_science_dispatch_and_errors(self):
        from stem07 import dispatch
        self.assertIn('Slope = 2',dispatch(('science','fit 0 s:1 m, 1 s:3 m, 2 s:5 m')))
        self.assertIn('Check the formula',dispatch(('science','weighted 1 +/- 0 m, 2 +/- 0 m')))
