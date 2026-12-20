from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch
import numpy as np
from assistant import Assistant
import context99, teacher11


class ReferenceChat(TestCase):
    def test_ranking(self):
        q = "Who painted the Mona Lisa?"
        rows = [
            ("Other", "Other text", "Wikipedia"),
            ("Painting", "Leonardo da Vinci painted it.", "Wikipedia"),
        ]
        with patch("evidence97.shortlist", return_value=rows), patch(
            "cross74.scores"
        ) as rank:
            rank.return_value = np.array([1, 4])
            self.assertEqual(
                context99.retrieve(q), ("Painting", "Wikipedia", rows[1][1])
            )
            rank.return_value = np.array([1, 2])
            self.assertIsNone(context99.retrieve(q))
            rank.side_effect = FileNotFoundError
            self.assertIsNone(context99.retrieve(q))

    def test_chat(self):
        with TemporaryDirectory() as d, patch(
            "context99.retrieve", return_value=("Painting", "Wikipedia", "A portrait.")
        ) as search, patch("teacher11.complete", return_value="Leonardo") as gen:
            app = Assistant(
                dict(
                    models={teacher11.NAME: "mock.gguf"},
                    profiles={"Reference QA": "Short", "Default": ""},
                    index=False,
                    packs_db=Path(d) / "packs",
                ),
                Path(d) / "chat",
            )
            app.loaded = teacher11.NAME
            app.engine = Mock()
            app.engine.tokenize.return_value = [1]
            app.engine.n_ctx.return_value = 2048
            q = "Who painted the Mona Lisa?"

            def ask(profile):
                return app.ask(q, profile, teacher11.NAME, profile)

            self.assertEqual(ask("Default")[1], "Leonardo")
            search.assert_not_called()
            route, text = ask("Reference QA")
            self.assertIn("Reference QA", route)
            self.assertIn("A portrait.", text)
            self.assertTrue(gen.call_args.args[1][-1]["content"].endswith(q))
            app.engine.n_ctx.return_value = 192
            self.assertEqual(ask("Reference QA")[1], "Leonardo")
            self.assertEqual(gen.call_args.args[1][-1]["content"], q)
