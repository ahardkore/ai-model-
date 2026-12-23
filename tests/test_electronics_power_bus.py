"""Pull-up timing definitions and dimensioned constant-power runtime estimates."""
import math
import unittest
from electronics_tools import calculate

class PowerBus(unittest.TestCase):
    def value(self,text,label):
        return float(text.split(label+' = ',1)[1].split()[0])
    def test_pullup_known_rc_timing(self):
        result=calculate('pullup 3.3 V, 4.7 kohm, 100 pF')
        self.assertAlmostEqual(self.value(result,'RC time constant'),470e-9,places=15)
        self.assertAlmostEqual(self.value(result,'Rise time, 10%-90% of rail'),math.log(9)*470e-9,places=15)
        self.assertAlmostEqual(self.value(result,'Rise time, 30%-70% of rail'),math.log(7/3)*470e-9,places=15)
        self.assertIn('not receiver logic thresholds',result)
        self.assertIn('no maximum bus clock',result)
    def test_pullup_sink_current_and_power(self):
        result=calculate('pullup 5 V, 1 kohm, 1 nF')
        self.assertEqual(self.value(result,'Ideal LOW-state sink current (VOL = 0)'),.005)
        self.assertEqual(self.value(result,'Ideal LOW-state resistor dissipation'),.025)
        self.assertIn('parallel pull-ups',result)
    def test_battery_energy_runtime_and_efficiency(self):
        result=calculate('battery 10 Wh, 2 W, 85 %')
        self.assertEqual(self.value(result,'Estimated energy delivered to load'),8.5)
        self.assertEqual(self.value(result,'Idealized runtime'),4.25)
        self.assertAlmostEqual(self.value(result,'Equivalent battery-side constant power estimate'),2/.85,places=9)
        self.assertIn('does not size a charger',result)
    def test_joules_and_milliwatts(self):
        result=calculate('battery 3600 J, 100 mW, 100 %')
        self.assertEqual(self.value(result,'Idealized runtime'),10)
        self.assertIn('Do not substitute mAh',result)
    def test_lower_efficiency_shortens_runtime(self):
        ideal=self.value(calculate('battery 10 Wh, 1 W, 100 %'),'Idealized runtime')
        reduced=self.value(calculate('battery 10 Wh, 1 W, 50 %'),'Idealized runtime')
        self.assertEqual(reduced,ideal/2)
    def test_invalid_dimensions_zero_and_limits(self):
        import pint
        invalid=['pullup 230 V, 1 kohm, 1 nF','pullup 3.3 V, 0 ohm, 1 nF',
                 'pullup 3.3 V, 1 kohm, 0 F','pullup 3.3 V, 1e308 ohm, 1e308 F',
                 'battery 1000 mAh, 2 W, 90 %','battery 10 Wh, 0 W, 90 %',
                 'battery 10 Wh, 1 W, 0 %','battery 10 Wh, 1 W, 101 %',
                 'battery -10 Wh, 1 W, 90 %','battery 10 W, 1 Wh, 90 %',
                 'battery 1e308 Wh, 1e-308 W, 90 %']
        for text in invalid:
            with self.subTest(text=text),self.assertRaises((ValueError,pint.errors.PintError)):
                calculate(text)
    def test_science_dispatch(self):
        from stem07 import dispatch
        self.assertIn('Idealized runtime = 4.25 h',dispatch(('science','electronics battery 10 Wh, 2 W, 85 %')))
        self.assertIn('Check the formula',dispatch(('science','electronics pullup 3.3 V, 0 ohm, 1 nF')))
