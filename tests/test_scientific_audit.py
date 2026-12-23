"""Audit regressions and independent reference calculations; no model calls."""
import math
from fractions import Fraction
import random
import re
import unittest
from reasoning_tools import tool_route
from science07 import quantity, formula
from stem_measurements import calculate

class ScientificAudit(unittest.TestCase):
    def test_si_symbol_case_is_not_destroyed_by_fast_router(self):
        from stem07 import dispatch,translate
        for text in ('convert 1 Mm to m','convert 1 m to Mm','convert 1 MM to mm'):
            self.assertIsNone(tool_route(text))
        self.assertEqual(dispatch(translate('convert 1 Mm to m')),'1000000 m')
        self.assertEqual(tool_route('convert 1 mm to m')[1],'0.001 m')
    def test_nonzero_quantity_and_uncertainty_underflow_are_rejected(self):
        for text in ('1e-999 m','-1e-999 m'):
            with self.assertRaisesRegex(ValueError,'underflow'):quantity(text)
        self.assertEqual(quantity('0e-999 m').magnitude,0)
        with self.assertRaisesRegex(ValueError,'underflow'):
            calculate('uncertainty add 1 +/- 1e-999 m, 1 +/- 0 m')
    def test_temperature_aliases_cannot_be_used_as_deltas(self):
        for unit in ('degC','celsius','degree_Celsius','degF','fahrenheit'):
            with self.subTest(unit=unit),self.assertRaisesRegex(ValueError,'temperature difference'):
                formula('heat','1 kg, 100 J/kg/K, 10 '+unit)
        self.assertTrue(formula('heat','1 kg, 100 J/kg/K, 10 delta_degC').startswith('1000 J'))
        self.assertTrue(formula('heat','1 kg, 100 J/kg/K, 10 K').startswith('1000 J'))
    def test_quotient_does_not_square_a_tiny_denominator(self):
        result=calculate('uncertainty divide 1e-200 +/- 1e-210 m, 1e-200 +/- 1e-210 s')
        self.assertEqual(float(result.split()[0]),1)
        self.assertAlmostEqual(float(result.split()[2])/1e-10,math.sqrt(2),places=9)
    def test_zero_product_warns_about_vanishing_first_order_terms(self):
        result=calculate('uncertainty multiply 0 +/- 1 m, 0 +/- 1 m')
        self.assertIn('misses higher-order uncertainty',result)
    def test_fit_with_extreme_scale_and_zero_covariance(self):
        result=calculate('fit -1e-200 s:1e200 m, 0 s:-2e200 m, 1e-200 s:1e200 m')
        self.assertIn('Slope = 0',result)
        self.assertIn('R^2 = 0',result)
    def test_inductive_reactance_avoids_intermediate_overflow(self):
        from electronics_tools import calculate as electronics
        result=electronics('inductive 1e308 Hz, 1e-308 H')
        self.assertIn('Reactance magnitude = 6.283185307 ohm',result)
    def test_regression_matches_independent_exact_rational_reference(self):
        rng=random.Random(472)
        for _ in range(30):
            xs=list(range(6)); ys=[rng.randrange(-20,21) for _ in xs]
            n=len(xs); sx=sum(xs); sy=sum(ys)
            slope=Fraction(n*sum(x*y for x,y in zip(xs,ys))-sx*sy,n*sum(x*x for x in xs)-sx*sx)
            intercept=Fraction(sy,n)-slope*Fraction(sx,n)
            source=', '.join(f'{x} s:{y} m' for x,y in zip(xs,ys))
            result=calculate('fit '+source)
            actual_slope=float(re.search(r'Slope = (\S+)',result)[1])
            actual_intercept=float(re.search(r'Intercept = (\S+)',result)[1])
            self.assertAlmostEqual(actual_slope,float(slope),places=8)
            self.assertAlmostEqual(actual_intercept,float(intercept),places=8)
    def test_uncertainty_result_is_invariant_under_unit_rescaling(self):
        first=calculate('uncertainty divide 10 +/- 0.2 m, 2 +/- 0.1 s')
        second=calculate('uncertainty divide 1000 +/- 20 cm, 2000 +/- 100 ms')
        self.assertEqual(first.splitlines()[0],second.splitlines()[0])
