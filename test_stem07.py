import math
import tempfile
from pathlib import Path
import unittest
from assistant import Assistant
import stem07
try:
    import sympy,pint,periodictable,numpy
except ImportError:
    sympy=None


@unittest.skipUnless(sympy,'Install optional STEM dependencies')
class Science(unittest.TestCase):
    def test_formulas(self):
        import stem_lab
        result=stem_lab.run()
        self.assertEqual(result['correct'],79,[r for r in result['cases'] if not r['correct']])

    def test_chem(self):
        from science07 import calculate
        self.assertEqual(calculate('balance H2 + O2 -> H2O'),'2 H2 + O2 → 2 H2O (atom counts verified)')
        self.assertIn('4 Fe + 3 O2 → 2 Fe2O3',calculate('balance Fe + O2 -> Fe2O3'))
        self.assertIn('atomic number 26',calculate('element Fe'))
        with self.assertRaises(ValueError):
            calculate('balance Na -> K')
        self.assertIn('alveoli',calculate('bio lungs'))

    def test_dimensions(self):
        from science07 import calculate,convert
        with self.assertRaises(pint.DimensionalityError):
            convert('2 s to kg')
        with self.assertRaises(pint.DimensionalityError):
            calculate('force 3 kg,5 m')
        with self.assertRaises(ValueError):
            calculate('heat 1,10,30 degC')
        self.assertIn('[mass]',calculate('dimensions N'))

    def test_solution_chemistry(self):
        from science07 import calculate
        self.assertTrue(calculate('molarity 0.5 mol, 2 L').startswith('0.25 mol/L'))
        self.assertTrue(calculate('solute 200 mmol/L, 500 mL').startswith('0.1 mol'))
        self.assertTrue(calculate('solution_volume 100 mmol, 0.2 mol/L').startswith('0.5 L'))
        answer = calculate('dilution 1 mol/L, 100 mmol/L, 250 mL')
        self.assertTrue(answer.startswith('0.025 L'), answer)
        self.assertIn('final volume', answer)
        self.assertTrue(calculate('dilution 1, 0, 1').startswith('0 L'))
        self.assertTrue(calculate('dilution 1, 1, 1').startswith('1 L'))
        for bad in ('molarity -1, 2', 'molarity 1, 0', 'solute -1, 1', 'solute 1, -1',
                    'solution_volume -1, 1', 'solution_volume 1, 0',
                    'dilution 0, 0, 1', 'dilution 1, -1, 1', 'dilution 1, 2, 1', 'dilution 1, 1, 0'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                calculate(bad)
        with self.assertRaises(pint.DimensionalityError):
            calculate('solute 1 kg, 1 L')
        self.assertIn('cannot exceed', stem07.dispatch(('science', 'dilution 1, 2, 1')))

    def test_engineering_and_gas_input_validation(self):
        from science07 import calculate
        self.assertTrue(calculate('divider 12 V, 1 kohm, 2 kohm').startswith('8 V'))
        self.assertTrue(calculate('gas 1 mol, 300 K, 1 L').startswith('2494338.785 Pa'))
        for bad in ('divider 12, -1, 2', 'divider 12, 0, 0', 'gas -1, 300, 1', 'gas 1, 300, 0', 'gas 1, -1, 1'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                calculate(bad)

    def test_wave_calculations(self):
        from science07 import calculate
        self.assertTrue(calculate('wave_speed 2 kHz, 50 cm').startswith('1000 m/s'))
        self.assertTrue(calculate('wave_frequency 1 km/s, 50 cm').startswith('2000 Hz'))
        self.assertTrue(calculate('wave_length 1 km/s, 2 kHz').startswith('0.5 m'))
        answer = calculate('photon_energy 5e14 Hz')
        self.assertTrue(answer.startswith('3.313035075e-19 J'), answer)
        self.assertIn('per photon', answer)
        self.assertIn('same medium', calculate('wave_length 343, 440'))
        for bad in ('wave_speed 0, 1', 'wave_speed 1, -1', 'wave_frequency -1, 1',
                    'wave_frequency 1, 0', 'wave_length 1, 0', 'wave_length -1, 1',
                    'photon_energy 0', 'photon_energy -1'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                calculate(bad)
        for bad in ('wave_frequency 1 m/s, 1 kg',):
            with self.subTest(bad=bad), self.assertRaises(pint.DimensionalityError):
                calculate(bad)
        for bad in ('wave_speed 1 rad/s, 1 m', 'photon_energy 1 m', 'photon_energy 1 rpm', 'wave_length 1 m/s, 1 degree/s'):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, 'cycles per second'):
                calculate(bad)
        self.assertIn('must be positive', stem07.dispatch(('science', 'wave_length 1, 0')))

    def test_natural_science_translation(self):
        cases = {
            'What is the wave speed if frequency is 2 kHz and wavelength is 50 cm?': 'wave_speed 2 kHz, 50 cm',
            'Find wavelength with wave speed = 343 m/s and frequency = 440 Hz': 'wave_length 343 m/s, 440 Hz',
            'Calculate the force when acceleration is 2 m/s^2 and mass is 3 kg': 'force 3 kg, 2 m/s^2',
            'Calculate force if mass is 3 kg and acceleration is 2 m/s²': 'force 3 kg, 2 m/s²',
            'What is the photon energy if frequency is 5e14 Hz?': 'photon_energy 5e14 Hz',
            'Find stock volume with final volume = 250 mL, target concentration = 0.1 mol/L and stock concentration = 1 mol/L': 'dilution 1 mol/L, 0.1 mol/L, 250 mL',
            'What is molarity if solution volume is 2 L and solute amount is 0.5 mol?': 'molarity 0.5 mol, 2 L',
            'Find the ideal gas pressure if volume is 1 L, amount is 1 mol, and temperature is 25 °C.': 'gas 1 mol, 25 °C, 1 L',
        }
        for question, expected in cases.items():
            with self.subTest(question=question):
                self.assertEqual(stem07.translate(question), ('science', expected))
        for question in ('What is wave speed if frequency is 2 kHz?',
                         'What is wave speed if frequency is 2 and wavelength is 3?',
                         'What is wave speed if frequency is 2 Hz and frequency is 3 Hz?',
                         'What is wave speed if frequency is 2 Hz and wavelength is 3 m and mass is 1 kg?',
                         'Explain wave speed if frequency is 2 Hz and wavelength is 3 m',
                         '/science wave_speed 2 Hz, 3 m'):
            with self.subTest(question=question):
                self.assertIsNone(stem07.natural_science(question))
        self.assertIsNone(stem07.natural_science('x' * 1001))

    def test_symbolic(self):
        from math07 import calculate
        for bad in ['open("test")','x.__class__','1/0','10**100000','[x]']:
            with self.assertRaises(ValueError):
                calculate(bad)
        self.assertIn('No two-sided',calculate('limit 1/x,0'))
        self.assertTrue(calculate('root cos(x)-x,1').startswith('0.739085'))

    def test_words(self):
        import word07
        self.assertEqual(word07.parse('A 25% share of $2,000')[0],[.25,2000])
        self.assertIsNone(word07.predict('just words'))
        self.assertEqual(len(word07.programs([1,2,3])),108)
        self.assertIn('Inferred calculation',stem07.dispatch(('word','A bag contains 7 red and 2 blue balls. How many balls?')))

    def test_assistant(self):
        with tempfile.TemporaryDirectory() as tmp:
            bot=Assistant(dict(profiles={'Default':''},index=False),Path(tmp)/'s.db')
            def ask(q):
                return bot.ask(q,'demo','Local tools','Default')[1]
            self.assertEqual(ask('I have three batteries rated at 12 volts each. They are connected in series. What is the total voltage?'),'36 V')
            self.assertIn('20 N',ask('What is the force on a 10 kg mass accelerating at 2 m/s²?'))
            self.assertEqual(ask('What is 18% of 250?'),'45')
            self.assertIn('verified',ask('/math solve x^2-4=0'))
            self.assertEqual(ask('Convert 2 hours to seconds'),'7200 seconds')
            self.assertEqual(ask('I have 8 boxes of 3 pens each. I sell 4. How many pens remain?'),'20')
            self.assertEqual(ask('/calc 1+2'),'3')
            self.assertTrue(ask('/science dilution 1 mol/L, 0.1 mol/L, 250 mL').startswith('0.025 L'))
            self.assertIn('cannot exceed', ask('/science dilution 1, 2, 1'))
            self.assertTrue(ask('/science wave_speed 2 kHz, 50 cm').startswith('1000 m/s'))
            self.assertIn('must be positive', ask('/science wave_length 1, 0'))
            answer = ask('What is the wave speed if wavelength is 50 cm and frequency is 2 kHz?')
            self.assertIn('Interpreted calculation: wave_speed 2 kHz, 50 cm', answer)
            self.assertIn('1000 m/s', answer)
            self.assertIn('cannot exceed', ask('Find stock volume if stock concentration is 1 mol/L and target concentration is 2 mol/L and final volume is 1 L'))
