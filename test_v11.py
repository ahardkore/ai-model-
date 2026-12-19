import unittest
from unittest.mock import patch
import teacher11


class TeacherTests(unittest.TestCase):
    def test_choice(self):
        import numpy as np

        with patch.object(teacher11, "logits", return_value=np.array([1, 3])) as score:
            self.assertIn("2: blue", teacher11.choose(None, "Color? | red | blue"))
            self.assertIn("Use", teacher11.choose(None, "Color? | red | "))
            score.assert_called_once_with(None, "Color?", ["red", "blue"])

    def test_budget(self):
        class Engine:
            def n_ctx(self):
                return 300

            def tokenize(self, data, **kwargs):
                return data

            def detokenize(self, data):
                return data

        with patch.object(teacher11, "complete", return_value="Paris") as generate:
            teacher11.synthesize(Engine(), "Where?", ["a" * 500, "Paris"])
            prompt = generate.call_args.args[1][0]["content"]
            self.assertIn("Passage 2: Paris", prompt)
            self.assertNotIn("a" * 100, prompt)
