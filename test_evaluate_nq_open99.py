import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import evaluate_nq_open99


class NQOpenEvaluator(unittest.TestCase):
    def test_filters_exact_train_overlap_and_scores_without_answer_input(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "dev.jsonl"
            train = root / "train"
            train.mkdir()
            source.write_text(
                "\n".join(
                    json.dumps(row)
                    for row in [
                        {"question": "Seen in train?", "answer": ["old"]},
                        {"question": "Who wrote Hamlet?", "answer": ["William Shakespeare"]},
                    ]
                ),
                encoding="utf-8",
            )
            app = MagicMock()
            app.ask.return_value = ("Guide", "Try a model.")
            with patch("evaluate_nq_open99.cases", return_value=[("Seen in train?", [])]), patch(
                "evaluate_nq_open99.Assistant", return_value=app
            ):
                report = evaluate_nq_open99.run(source, train, root / "packs.db", 1, 2)
            self.assertEqual(report["exact_normalized_train_question_overlaps_excluded"], 1)
            self.assertEqual(report["metrics"]["questions"], 1)
            self.assertEqual(report["metrics"]["coverage"], 0)
            args = app.ask.call_args.args
            self.assertEqual(args[0], "Who wrote Hamlet?")
            self.assertNotIn("William Shakespeare", args)

    def test_load_rejects_invalid_record_shape(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "dev.jsonl"
            path.write_text(
                json.dumps({"question": "missing answers"}) + "\n"
                + json.dumps({"question": "valid", "answer": ["value"]}),
                encoding="utf-8",
            )
            rows, excluded = evaluate_nq_open99.load(path, set())
            self.assertEqual(excluded, 0)
            self.assertEqual(rows, [{"question": "valid", "answers": ["value"]}])


if __name__ == "__main__":
    unittest.main()
