import unittest, gzip, json, hashlib
from pathlib import Path
import manuals21 as m


class ManualsTests(unittest.TestCase):
    def test_corpus(self):
        rows = json.loads(gzip.decompress(m.DATA.read_bytes()))
        report = json.loads((m.ROOT / "run.json").read_text())
        self.assertEqual(set(r[0] for r in rows), set(m.FILES.values()))
        self.assertEqual(len(set(r[1] for r in rows)), len(rows))
        for split in ("train", "valid"):
            text = "".join(b + "\n" for _, b, s in rows if s == split)
            self.assertEqual(
                hashlib.sha256(text.encode()).hexdigest(), report["config"][split]
            )

    def test_lookup(self):
        self.assertIn("FM 7-22", m.respond("spiritual readiness"))
        self.assertIn("Use /manual", m.respond("the"))
        self.assertIn("No matching", m.respond("zxyqqq"))
