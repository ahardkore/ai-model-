"""Color-band reading and DC divider loading with independent circuit checks."""
import unittest
from electronics_tools import calculate

class Components(unittest.TestCase):
    def value(self,result,label):
        return float(result.split(label+' = ',1)[1].split()[0])
    def test_four_band_values_and_tolerance(self):
        result=calculate('bands yellow violet red gold')
        self.assertIn('Nominal resistance = 4700 ohm',result)
        self.assertIn('4465 to 4935 ohm',result)
        self.assertIn('No power rating',result)
    def test_five_band_and_fractional_multiplier(self):
        self.assertIn('Nominal resistance = 10000 ohm',calculate('bands brown black black red brown'))
        self.assertIn('Nominal resistance = 1 ohm',calculate('bands brown black gold gold'))
        self.assertIn('Nominal resistance = 0.1 ohm',calculate('bands brown black silver silver'))
    def test_color_case_alias_and_comma_separators(self):
        self.assertIn('Nominal resistance = 820 ohm',calculate('bands GREY, red, brown, GOLD'))
    def test_rejects_invalid_and_unsupported_band_patterns(self):
        for colors in ('black black red gold','gold black red gold','brown black red orange',
                       'brown black red','brown black black red brown blue','brown black pink gold',
                       'brown black red gold __import__(os)'):
            with self.subTest(colors=colors),self.assertRaises(ValueError): calculate('bands '+colors)
    def test_divider_voltage_kcl_and_power_conservation(self):
        result=calculate('loadeddivider 5 V, 10 kohm, 10 kohm, 10 kohm')
        self.assertAlmostEqual(self.value(result,'Unloaded output'),2.5)
        self.assertAlmostEqual(self.value(result,'Loaded output'),5/3,places=8)
        self.assertAlmostEqual(self.value(result,'Unloaded Thevenin resistance'),5000)
        source=self.value(result,'Supply current')
        branch=self.value(result,'Bottom-resistor current')+self.value(result,'Load current')
        self.assertAlmostEqual(source,branch,places=12)
        dissipation=sum(self.value(result,name+' dissipation') for name in ('Top-resistor','Bottom-resistor','Load'))
        self.assertAlmostEqual(5*source,dissipation,places=11)
    def test_light_and_heavy_loading_and_zero_supply(self):
        light=calculate('loadeddivider 5 V, 1 kohm, 1 kohm, 1 Gohm')
        heavy=calculate('loadeddivider 5 V, 1 kohm, 1 kohm, 1 ohm')
        self.assertLess(self.value(light,'Loading reduction from unloaded output'),.001)
        self.assertGreater(self.value(heavy,'Loading reduction from unloaded output'),99)
        zero=calculate('loadeddivider 0 V, 1 kohm, 1 kohm, 1 kohm')
        self.assertEqual(self.value(zero,'Supply current'),0)
        self.assertEqual(self.value(zero,'Loading reduction from unloaded output'),0)
    def test_invalid_component_values_units_and_scope(self):
        import pint
        for text in ('loadeddivider 5 V, 0 ohm, 1 ohm, 1 ohm',
                     'loadeddivider 5 V, 1 F, 1 ohm, 1 ohm',
                     'loadeddivider 5 V, 1e30 ohm, 1 ohm, 1 ohm',
                     'loadeddivider 230 V, 1 kohm, 1 kohm, 1 kohm',
                     'loadeddivider 5 V, 1 kohm, 1 kohm'):
            with self.subTest(text=text),self.assertRaises((ValueError,pint.errors.PintError)): calculate(text)
    def test_science_dispatch_and_help(self):
        from stem07 import dispatch
        self.assertIn('4700 ohm',dispatch(('science','electronics bands yellow violet red gold')))
        self.assertIn('Loaded output',dispatch(('science','electronics loadeddivider 5 V, 1 kohm, 1 kohm, 1 kohm')))
        self.assertIn('bands',dispatch(('science','electronics help')))
