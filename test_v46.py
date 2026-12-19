from unittest import TestCase
import web46


class Transfer(TestCase):
    def test_overlap(self):
        _, rows = web46.bank()
        self.assertEqual(len(rows), 1936)
        for tokens, _, row in rows[::200]:
            self.assertNotIn(row, web46.candidates(row["subject"].upper().strip("?")))

    def test_no_source(self):
        self.assertEqual(web46.candidates(""), [])
        self.assertEqual(web46.rank("example", [], []), [])

    def test_extra(self):
        q = "which character did natalie portman play in star wars"
        extra = web46.candidates(q)
        self.assertTrue(extra)
        self.assertIn(web46.rank(q, [], extra)[0], extra)
