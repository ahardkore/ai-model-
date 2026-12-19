import unittest
from unittest.mock import patch, Mock
import arithmetic38 as model
from build38 import compile_steps


class RetrievalTests(unittest.TestCase):
    def test_program(self):
        self.assertEqual(
            compile_steps("<<6*3=18>> <<18-2=16>> #### 16"),
            "step1 = 6*3\nanswer = step1-2",
        )
        self.assertIsNone(compile_steps("<<6*3=17>> #### 17"))
        self.assertIsNone(compile_steps("<<6*3=18>> #### 15"))

    def test_exclusion(self):
        q = model.index().execute("select question from examples limit 1").fetchone()[0]
        rows = model.select(q)
        self.assertEqual(len(rows), 3)
        self.assertNotIn(q, [r[0] for r in rows])

    def test_predict(self):
        net = Mock()
        net.tokenize.return_value = [1]
        net.n_ctx.return_value = 2048
        with patch.object(model.teacher11, "complete", return_value="answer=3*4") as fn:
            self.assertEqual(
                model.predict(net, "How many pens in 3 boxes of 4 pens?")[0], 12
            )
            self.assertEqual(len(fn.call_args.args[1]), 8)
