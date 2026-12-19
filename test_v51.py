import unittest
from unittest.mock import patch, Mock
import bridge51 as m


class FocusTests(unittest.TestCase):
    def test_link(self):
        docs = [
            ("Riverbird", "Riverbird was written by Clara Stone."),
            ("Clara Stone", "Clara Stone was born in Bristol."),
        ]
        q = "Where was the author of Riverbird born?"
        self.assertEqual(m.link(q, docs, (1, 0)), (0, 1, "Clara Stone"))
        net = Mock()
        net.select.return_value = ("Bristol", "quote")
        with patch("mobile20.load", return_value=net):
            result = m.respond(q + " | " + " | ".join(t + " :: " + b for t, b in docs))
            self.assertIn("Riverbird → Clara Stone", result)
            self.assertEqual(net.select.call_args.args[0], docs[1][1])

    def test_no_link(self):
        self.assertIsNone(
            m.link(
                "Compare Mars and Venus",
                [("Mars", "Mars or Venus"), ("Venus", "Venus")],
                (0, 1),
            )
        )
        self.assertIn("Use /bridge51", m.respond("missing"))
