"""All dashboard examples must exercise real calculator paths successfully."""
import unittest
from electronics_catalog import CATALOG
from electronics_tools import calculate

class Catalog(unittest.TestCase):
    def test_every_example_is_valid_and_labeled(self):
        self.assertEqual(len(CATALOG),13)
        for name,spec in CATALOG.items():
            with self.subTest(name=name):
                self.assertTrue(spec['title']); self.assertTrue(spec['hint'])
                self.assertTrue(all(field['label'] and field['example'] for field in spec['fields']))
                text=name+' '+', '.join(field['example'] for field in spec['fields'])
                self.assertIn('Check datasheets',calculate(text))
