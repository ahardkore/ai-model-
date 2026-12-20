import json
import tempfile
import unittest
from pathlib import Path

import convert_gsm8k_to_arith99 as convert
import math67


class GSM8KConversion(unittest.TestCase):
    def test_composes_prior_annotated_steps(self):
        row = {
            "question": "Natalia sold clips to 48 friends in April, then half as many in May. How many altogether?",
            "answer": "Natalia sold 48/2 = <<48/2=24>>24 in May.\nShe sold 48+24 = <<48+24=72>>72 altogether.\n#### 72",
        }
        converted = convert.convert_record(row)
        self.assertEqual(converted["Equation"], "+ number0 / number0 2")
        numbers = [48]
        self.assertEqual(math67.execute(converted["Equation"], numbers)[0], 72)
        restored = converted["Question"]
        self.assertIn("number0", restored)

    def test_normalizes_spelled_cardinal_numbers_for_binding(self):
        self.assertEqual(convert.normalize_number_words("twenty-one plus eight"), "21 plus 8")
        self.assertEqual(convert.normalize_number_words("one hundred and twenty-five"), "one hundred and twenty-five")
        tokens, values = math67.parse("There are three boxes with twenty-one apples each")
        self.assertEqual(values, [3, 21])
        self.assertEqual(tokens.count("#"), 2)
        self.assertEqual(math67.parse("one hundred and twenty-five apples")[1], [])
        import math68
        numeric = math68.predict("Each notebook costs 5 dollars. How much will 7 notebooks cost?")
        spelled = math68.predict("Each notebook costs five dollars. How much will seven notebooks cost?")
        self.assertEqual(spelled, numeric)
        row = {
            "question": "There are three boxes with eight apples each. How many apples?",
            "answer": "3*8 = <<3*8=24>>24\n#### 24",
        }
        converted = convert.convert_record(row)
        self.assertEqual(converted["Numbers"], "3 8")
        self.assertEqual(math67.execute(converted["Equation"], [3, 8])[0], 24)

    def test_uses_prior_calculation_for_derived_decimal(self):
        row = {
            "question": "Weng earns $12 an hour and babysat 50 minutes. How much did she earn?",
            "answer": "The rate is 12/60 = $<<12/60=0.2>>0.2 per minute.\nShe earned 0.2*50 = $<<0.2*50=10>>10.\n#### 10",
        }
        converted = convert.convert_record(row)
        self.assertEqual(converted["Equation"], "* / number0 60 number1")
        self.assertEqual(math67.execute(converted["Equation"], [12, 50])[0], 10)

    def test_skips_examples_without_annotated_final_expression(self):
        with self.assertRaisesRegex(ValueError, "no target equation"):
            convert.convert_record({"question": "There are 2 apples.", "answer": "#### 5"})

    def test_convert_file_writes_only_supported_training_rows(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source, dest = root / "train.jsonl", root / "converted.csv"
            records = [
                {"question": "2 plus 3 gives what?", "answer": "2+3=<<2+3=5>>5\n#### 5"},
                {"question": "How many apples?", "answer": "#### 8"},
            ]
            source.write_text("\n".join(json.dumps(r) for r in records), encoding="utf-8")
            stats = convert.convert(source, dest)
            self.assertEqual(stats, {"records": 2, "converted": 1, "skipped": 1})
            self.assertIn("Equation", dest.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
