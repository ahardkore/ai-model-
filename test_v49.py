import unittest
import relation49 as m


class Relations(unittest.TestCase):
    def test_relation(self):
        q = "Who wrote the play?"
        self.assertGreater(
            m.alignment(q, "Who authored the play?"),
            m.alignment(q, "Who directed the play?"),
        )
        self.assertNotEqual(
            m.parse("What year was Paris founded?")[0],
            m.parse("Where was Paris founded?")[0],
        )

    def test_dates(self):
        q = "Who won in 2008?"
        self.assertGreater(m.alignment(q, q), m.alignment(q, "Who won in 2020?"))
        self.assertEqual(m.features(q, [dict(subject=q)]).shape, (1, 140))
