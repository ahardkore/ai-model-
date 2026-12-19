import unittest
from unittest.mock import patch, Mock
import arithmetic39 as model


class Structure(unittest.TestCase):
    def test_order(self):
        self.assertNotEqual(
            model.features("3 per hour for 4 hours"),
            model.features("4 hours at 3 per hour"),
        )

    def test_select(self):
        q = model.groups()["+"][0][0]
        rows = model.select(q)
        self.assertNotIn(q, [r[0] for r in rows])
        self.assertEqual(len(set(model.pattern(code) for _, code in rows)), 3)

    def test_prompt(self):
        net = Mock()
        net.tokenize.return_value = [1]
        net.n_ctx.return_value = 2048
        with patch.object(
            model.base.teacher11, "complete", return_value="answer=2"
        ), patch.object(model, "select", return_value=[("example", "answer=4")]) as fn:
            self.assertIn("answer=2", model.respond(net, "problem"))
            fn.assert_called_once_with("problem")
