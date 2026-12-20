import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import audit_nq_overlap99


class OverlapAudit(unittest.TestCase):
    def test_report_only_semantic_neighbors_without_gold_answers(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            dev = root / "dev.jsonl"
            dev.write_text(
                json.dumps({"question": "Exact train question?", "answer": ["secret gold"]})
                + "\n"
                + json.dumps({"question": "Paraphrased test question?", "answer": ["other gold"]})
                + "\n",
                encoding="utf-8",
            )
            nq = root / "nq"
            nq.mkdir()
            index = root / "index.npz"
            index.write_bytes(b"fixture-index")
            with patch("audit_nq_overlap99.cases", return_value=[("Exact train question?", ["not read"])]), patch(
                "audit_nq_overlap99.dense28.load",
                return_value=("digest", np.array([b"Exact train question?", b"Similar train question?"]), np.array([[1.0, 0.0], [0.9, 0.1]])),
            ), patch(
                "audit_nq_overlap99.semantic41.embed", return_value=np.array([[0.0, 1.0]])
            ):
                report = audit_nq_overlap99.run(dev, nq, index)
            self.assertEqual(report["dev_records"], 2)
            self.assertEqual(report["exact_normalized_train_question_overlaps"], 1)
            self.assertEqual(report["nonexact_dev_questions"], 1)
            self.assertEqual(report["nonexact_questions_scanned_for_embedding"], 1)
            self.assertEqual(report["highest_similarity_pairs_for_manual_review"][0]["train_question"], "Similar train question?")
            self.assertNotIn("secret gold", json.dumps(report))
            self.assertNotIn("other gold", json.dumps(report))


if __name__ == "__main__":
    unittest.main()
