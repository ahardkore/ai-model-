from unittest import TestCase
from arithmetic40 import template, quantities
from arithmetic37 import calculate


class TemplateTests(TestCase):
    def test_dependencies(self):
        code = template("4 bags of 8, minus 3", "step1 = 4*8\nanswer = step1-3")
        self.assertEqual(code, "step1 = x0*x1\nanswer = step1-x2")
        self.assertEqual(calculate("x0=3\nx1=10\nx2=2\n" + code), 28)

    def test_ambiguous(self):
        self.assertIsNone(template("3 and 3", "answer = 3+3"))
        self.assertIsNone(template("4 and 8", "answer = 4+8+99"))
        self.assertEqual(quantities("1,200.50 plus three"), ["1200.50", "3"])
