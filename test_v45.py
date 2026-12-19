import unittest
from unittest.mock import Mock, patch
import manual45 as m


class ManualTests(unittest.TestCase):
    def test_citation(self):
        self.assertEqual(
            m.complete(
                "Which manual is cited?", "Training", "FM 7-0, Training, describes"
            ),
            "FM 7-0, Training",
        )
        self.assertEqual(
            m.complete("What subject?", "Training", "FM 7-0, Training, describes"),
            "Training",
        )

    def test_label(self):
        net = Mock()
        net.scored.return_value = (9, "six weeks", "It takes six weeks.")
        with patch.object(
            m, "manual", return_value=[("A", "1-4. It takes six weeks.")]
        ), patch.object(
            m.answer43,
            "compare",
            return_value=(None, (8, "1-4", "1-4. It takes", "A", 0)),
        ):
            self.assertEqual(m.predict(net, "How long?")[0], "six weeks")
            net.scored.assert_called_once_with("It takes six weeks.", "How long?")

    def test_short(self):
        self.assertEqual(
            m.manual("training"), m.evidence33.manual("training", limit=12)
        )
        self.assertEqual(m.manual("the"), [])
