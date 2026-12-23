"""User-facing categories distinguish input dimensions, domains and ranges."""
import unittest
from stem07 import dispatch, science_error

class STEMErrors(unittest.TestCase):
    def test_incompatible_dimensions(self):
        result=dispatch(('science','mechanical torque 2 kg, 1 m'))
        self.assertIn('[incompatible units]',result)
        self.assertIn('field label',result)
    def test_unknown_symbol_and_case_guidance(self):
        result=dispatch(('science','mechanical torque 2 notarealunit, 1 m'))
        self.assertIn('[unknown unit]',result)
        self.assertIn('case-sensitive',result)
    def test_domain_error_and_division(self):
        result=dispatch(('science','electronics led 2 V, 3 V, 10 mA'))
        self.assertIn('[invalid input]',result)
        self.assertIn('Supply must exceed',result)
        self.assertIn('[undefined division]',dispatch(('science','current 5 V, 0 ohm')))
        self.assertIn('[invalid input]',dispatch(('science','electronics led 5 V, 2 V, -1 mA')))
    def test_numerical_range_has_no_valid_zero_claim(self):
        result=dispatch(('science','mechanical torque 1e-999 N, 1 m'))
        self.assertIn('[numerical range]',result)
        self.assertIn('not established as zero',result)
    def test_unexpected_errors_do_not_expose_internal_details(self):
        result=science_error(RuntimeError('private-internal-detail'))
        self.assertIn('[calculation unavailable]',result)
        self.assertNotIn('private-internal-detail',result)
    def test_success_results_unchanged(self):
        self.assertEqual(dispatch(('convert','100 cm to m')),'1 m')
        self.assertTrue(dispatch(('science','electronics led 5 V, 2 V, 10 mA')).startswith('Ideal resistance = 300 ohm'))
