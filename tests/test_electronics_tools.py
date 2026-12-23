"""Low-voltage electronics examples, limiting cases and explicit assumptions."""
import math
import unittest
from electronics_tools import calculate, preferred_resistor

class Electronics(unittest.TestCase):
    def test_led_uses_e12_ceiling_and_dissipation(self):
        result=calculate('led 5 V, 2 V, 10 mA')
        self.assertIn('Ideal resistance = 300 ohm',result)
        self.assertIn('rounded up) = 330 ohm',result)
        self.assertIn('dissipation = 0.02727272727 W',result)
        self.assertIn('not 5 V tolerant',result)
        self.assertIn('minimum LED Vf',result)
    def test_e12_never_rounds_down_and_stays_in_series(self):
        for value in (.001,.0099,.012,.1,1,10,82.1,100,120,300,330,820,999,1e6,1e9):
            chosen=preferred_resistor(value)
            self.assertGreaterEqual(chosen,value)
            self.assertLessEqual(chosen,1.5*value)
    def test_resistor_tolerance_and_rating_warning(self):
        result=calculate('resistor 5 V, 100 ohm, 0.25 W, 5 %')
        self.assertIn('Minimum resistance = 95 ohm',result)
        self.assertIn('WARNING: exceeds',result)
        self.assertIn('Supply tolerance',result)
        self.assertIn('NOT been established',calculate('resistor 5 V, 330 ohm, 0.25 W, 5 %'))
        self.assertIn('dissipation = 0 W',calculate('resistor 0 V, 330 ohm, 0.25 W, 0 %'))
    def test_rc_cutoff_and_time_constant(self):
        result=calculate('rcfilter 10 kohm, 100 nF')
        self.assertIn('Time constant = 0.001 s',result)
        self.assertIn('159.1549431 Hz',result)
        self.assertIn('negligible loading',result)
    def test_charge_discharge_endpoints_and_tau(self):
        self.assertIn('s: 0 V',calculate('rccharge 10 kohm, 100 uF, 5 V, 0 s'))
        self.assertIn('s: 5 V',calculate('rcdischarge 10 kohm, 100 uF, 5 V, 0 s'))
        charge=calculate('rccharge 10 kohm, 100 uF, 5 V, 1 s')
        discharge=calculate('rcdischarge 10 kohm, 100 uF, 5 V, 1 s')
        self.assertIn('s: 3.160602794 V',charge)
        self.assertIn('s: 1.839397206 V',discharge)
        self.assertIn('stored energy',discharge)
        self.assertIn('safe discharge have not been checked',discharge)
    def test_rejects_impossible_unsupported_and_extreme_inputs(self):
        import pint
        values=['led 2 V, 3 V, 10 mA','led 5 V, 2 V, 0 A','led 100 V, 2 V, 10 mA',
                'led 5 V, 2 V, -1 mA','led 5 A, 2 V, 10 mA',
                'resistor 5 V, 100 ohm, 1 W, 100 %','resistor 5 V, 0 ohm, 1 W, 5 %',
                'rcfilter 0 ohm, 1 F','rcfilter 1 ohm, -1 F','rccharge 1 ohm, 1 F, 5 V, -1 s',
                'rcfilter 1e308 ohm, 1e308 F','resistor 60 V, 1e-308 ohm, 1 W, 0 %',
                'led 5 V, 2 V','x'*2001]
        for text in values:
            with self.subTest(text=text[:80]),self.assertRaises((ValueError,pint.errors.PintError)):
                calculate(text)
    def test_existing_science_dispatch_and_help(self):
        from stem07 import dispatch
        self.assertIn('E12 nominal',dispatch(('science','electronics led 5 V, 2 V, 10 mA')))
        self.assertIn('Check the formula',dispatch(('science','electronics rcfilter 0 ohm, 1 F')))
        self.assertIn('rcdischarge',dispatch(('science','electronics help')))
