"""Worst-case static logic limits, regulator losses and ideal reactance."""
import unittest
from electronics_tools import calculate

class Interfaces(unittest.TestCase):
    def test_positive_logic_margins_are_qualified(self):
        result=calculate('logic 0.4 V, 2.9 V, 0.8 V, 2 V, 3.3 V, 3.6 V')
        self.assertIn('LOW noise margin = 0.4 V',result)
        self.assertIn('HIGH noise margin = 0.9 V',result)
        self.assertIn('Positive static',result)
        self.assertIn('not a recommended operating-limit check',result)
        self.assertIn('backfeeding',result)
    def test_threshold_and_overvoltage_failures_are_separate(self):
        result=calculate('logic 0.4 V, 2.4 V, 0.8 V, 3.5 V, 5 V, 5.5 V')
        self.assertIn('threshold is not guaranteed',result)
        result=calculate('logic 0.4 V, 4 V, 0.8 V, 2 V, 5 V, 3.6 V')
        self.assertIn('exceeds receiver absolute maximum',result)
        self.assertIn('zero noise margin',calculate('logic 0.4 V, 2 V, 0.4 V, 2 V, 3 V, 3.6 V'))
    def test_regulator_load_losses_and_zero_load_qualification(self):
        result=calculate('linearreg 12 V, 5 V, 200 mA')
        self.assertIn('Load output power = 1 W',result)
        self.assertIn('dissipation estimate = 1.4 W',result)
        self.assertIn('41.66666667 %',result)
        self.assertIn('thermal resistance',result)
        result=calculate('linearreg 12 V, 5 V, 0 A')
        self.assertIn('undefined at zero load',result)
        self.assertIn('zero-load loss is NOT established as zero',result)
    def test_reactance_sign_and_frequency_units(self):
        cap=calculate('capacitive 1 kHz, 100 nF')
        self.assertIn('1591.549431 ohm',cap); self.assertIn('Zc = -j*Xc',cap)
        coil=calculate('inductive 1000 Hz, 10 mH')
        self.assertIn('62.83185307 ohm',coil); self.assertIn('Zl = +j*Xl',coil)
    def test_invalid_data_and_frequency_ambiguity(self):
        import pint
        cases=['logic 3 V, 2 V, 0.8 V, 2 V, 3 V, 3.6 V',
               'logic 0.4 V, 2.9 V, 2 V, 1 V, 3.3 V, 3.6 V',
               'linearreg 5 V, 12 V, 1 A','linearreg 5 V, 5 V, 0 A',
               'linearreg 230 V, 5 V, 1 A','linearreg 12 V, 5 V, -1 A',
               'capacitive 0 Hz, 100 nF','capacitive 1 rad/s, 100 nF',
               'inductive 60 rpm, 1 H','inductive 1 kHz, 0 H','inductive 1 kHz, 1 F']
        for text in cases:
            with self.subTest(text=text),self.assertRaises((ValueError,pint.errors.PintError)):
                calculate(text)
    def test_assistant_science_dispatch_remains_available(self):
        from stem07 import dispatch
        self.assertIn('1.4 W',dispatch(('science','electronics linearreg 12 V, 5 V, 200 mA')))
        self.assertIn('Check the formula',dispatch(('science','electronics inductive 1 rad/s, 1 H')))
