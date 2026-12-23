"""Physical dimensions, uncertain sequence identities and Python context checking."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from subject_tools import calculate

class SubjectReliability(unittest.TestCase):
    def test_stress_mixed_units_and_zero_force(self):
        result=calculate('mechanical','stress 1 kN, 100 mm^2')
        self.assertIn('10000000 Pa',result)
        self.assertIn('buckling',result)
        self.assertIn('0 Pa',calculate('mechanical','stress 0 N, 1 cm^2'))
        with self.assertRaises(ValueError): calculate('mechanical','stress 1 N, 0 m^2')
    def test_amount_uses_supplied_molar_mass(self):
        result=calculate('chemistry','amount 18 g, 18 g/mol')
        self.assertIn('1 mol',result)
        self.assertIn('purity',result)
        self.assertIn('1 mol',calculate('chemistry','amount 1000 mg, 1 g/mol'))
        with self.assertRaises(ValueError): calculate('chemistry','amount 1 g, 0 g/mol')
    def test_molar_mass_and_area_dimensions_rejected(self):
        import pint
        for subject,text in [('chemistry','amount 1 g, 1 mol/g'),('mechanical','stress 1 N, 1 m')]:
            with self.subTest(subject=subject),self.assertRaises(pint.errors.PintError): calculate(subject,text)
    def test_sequence_unknowns_are_not_confirmed_matches(self):
        result=calculate('biology','compare ACGTN, ACGTA')
        self.assertIn('Known position matches = 4',result)
        self.assertIn('80 to 100 %',result)
        result=calculate('biology','compare NN, NN')
        self.assertIn('matches = 0',result)
        self.assertIn('undefined',result)
        self.assertIn('0 to 100 %',result)
    def test_sequence_mismatches_and_input_validation(self):
        result=calculate('biology','compare AC, AT')
        self.assertIn('mismatches = 1',result)
        self.assertIn('50 to 50 %',result)
        for body in ('compare AC, A','compare AU, AT','compare , AC'):
            with self.subTest(body=body),self.assertRaises(ValueError): calculate('biology',body)
    def test_python_context_errors_rejected_without_execution(self):
        for source in ('return 1','break','continue','nonlocal x','await f()'):
            with self.subTest(source=source):
                result=calculate('programming','inspect '+source)
                self.assertIn('context/syntax error',result)
                self.assertIn('not executed',result)
        self.assertIn('No findings',calculate('programming','inspect def f():\n return 1'))
    def test_compile_never_runs_imports_or_writes(self):
        with TemporaryDirectory() as directory:
            path=Path(directory)/'must-not-exist'
            source=f'from pathlib import Path\nPath({str(path)!r}).write_text("executed")'
            self.assertIn('NOT executed',calculate('programming','inspect '+source))
            self.assertFalse(path.exists())
