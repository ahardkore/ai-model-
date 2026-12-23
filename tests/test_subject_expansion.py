"""Pulley energy accounting, entity counts, calibration and static diagnostics."""
import unittest
from subject_tools import calculate

class SubjectExpansion(unittest.TestCase):
    def test_pulley_effort_travel_and_work(self):
        result=calculate('mechanical','pulley 400 N, 4, 80 %, 0.5 m')
        self.assertIn('effort magnitude = 125 N',result)
        self.assertIn('rope travel = 2 m',result)
        self.assertIn('Load work = 200 J',result)
        self.assertIn('input work = 250 J',result)
        self.assertIn('safe working loads',result)
    def test_pulley_rejects_invalid_strands_and_efficiency(self):
        for body in ('400 N, 0, 80 %, 1 m','400 N, 2.5, 80 %, 1 m','400 N, 4, 0 %, 1 m','400 N, 4, 101 %, 1 m'):
            with self.subTest(body=body),self.assertRaises(ValueError):
                calculate('mechanical','pulley '+body)
    def test_entities_mole_units_and_zero(self):
        result=calculate('chemistry','particles 2 mol')
        self.assertIn('1.204428152e+24',result)
        self.assertIn('exact SI constant',result)
        self.assertIn('6.02214076e+20',calculate('chemistry','particles 1 mmol'))
        self.assertIn('Entity count = 0;',calculate('chemistry','particles 0 mol'))
    def test_entity_count_requires_amount_not_mass(self):
        import pint
        with self.assertRaises(pint.errors.PintError): calculate('chemistry','particles 2 g')
    def test_scale_bar_calibration_with_mixed_units(self):
        result=calculate('biology','scalebar 20 mm, 10 um, 5 cm')
        self.assertIn('feature length = 25 um',result)
        self.assertIn('distortion',result)
        with self.assertRaises(ValueError): calculate('biology','scalebar 0 mm, 10 um, 5 cm')
    def test_extra_static_checks(self):
        result=calculate('programming','inspect d = {"a": 1, "a": 2}\nx = 2\nassert (x == 3, "wrong")\nif x is 2: pass')
        self.assertIn('duplicate literal dictionary key',result)
        self.assertIn('tuple assertion is always truthy',result)
        self.assertIn('identity comparison with a value literal',result)
        self.assertIn('NOT executed',result)
    def test_no_false_positive_for_none_identity_or_distinct_keys(self):
        result=calculate('programming','inspect d = {"a": 1, "b": 2}\nif d is not None: pass\nassert len(d) == 2')
        self.assertIn('No findings',result)
        result=calculate('programming','inspect d = {1: "a", True: "b"}')
        self.assertIn('duplicate literal dictionary key',result)
    def test_help_and_existing_dispatch(self):
        from stem07 import dispatch
        self.assertIn('particles',calculate('chemistry','help'))
        self.assertIn('feature length = 25 um',dispatch(('science','biology scalebar 20 mm, 10 um, 50 mm')))
