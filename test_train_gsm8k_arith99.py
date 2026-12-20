import tempfile
import unittest
from pathlib import Path

from train_gsm8k_arith99 import train


class GSM8KTrainOnly(unittest.TestCase):
    def test_rejects_test_split_before_reading_or_writing(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            test = root / "test.jsonl"
            test.write_text("", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Refusing non-training split"):
                train(test, root / "model.npz")
            self.assertFalse((root / "model.npz").exists())


if __name__ == "__main__":
    unittest.main()
