import json, tempfile, unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch
import compare35 as bench


class ResumeTests(unittest.TestCase):
    def test_resume_after_partial_batch(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(
            StringIO()
        ), patch.object(bench.teacher11, "load", return_value=None), patch.object(
            bench.arithmetic35, "predict", return_value=(1, "")
        ) as candidate, patch.object(
            bench.arithmetic12, "predict", side_effect=[None, InterruptedError]
        ) as baseline:
            folder = Path(tmp)
            data = folder / "data.jsonl"
            data.write_text(
                "".join(
                    json.dumps(dict(question=str(i), answer="#### 1")) + "\n"
                    for i in range(259)
                )
            )
            with self.assertRaises(InterruptedError):
                bench.run(data, folder)
            self.assertEqual(candidate.call_count, 8)
            baseline.side_effect = None
            baseline.return_value = (1, "")
            bench.run(data, folder)
            self.assertEqual(candidate.call_count, 259)
            self.assertEqual(baseline.call_count, 260)
            reports = [
                json.loads((folder / f"paired-{i}.json").read_text())["scores"]
                for i in (0, 64, 256)
            ]
            self.assertEqual([r["total"] for r in reports], [64, 192, 3])
            self.assertEqual(reports[0]["fixed"], 1)
            self.assertEqual(reports[0]["old_attempts"], 63)
