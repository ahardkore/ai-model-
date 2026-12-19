from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import manual78, audit77, links76
from assistant import Assistant


class ManualAnswers(TestCase):
    def test_complete_phrase(self):
        self.assertEqual(
            manual78.expand(
                "What type of thinking is described?",
                "Creative",
                "Creative thinking offers alternatives.",
            ),
            "Creative thinking",
        )
        self.assertEqual(
            manual78.expand(
                "Which cognitive load refers to presentation?",
                "Extraneous cognitive",
                "Extraneous cognitive load refers to presentation.",
            ),
            "Extraneous cognitive load",
        )
        self.assertEqual(
            manual78.expand(
                "What substance increases drowsiness?",
                "Alcohol",
                "Alcohol increases drowsiness.",
            ),
            "Alcohol",
        )
        self.assertEqual(
            manual78.expand(
                "Which leaders have opportunities?",
                "Reserve Component leaders",
                "Reserve Component leaders have opportunities.",
            ),
            "Reserve Component leaders",
        )

    def test_frozen_references(self):
        self.assertEqual(len(list(audit77.cases())), 68)

    def test_routes(self):
        with TemporaryDirectory() as d, patch(
            "manual78.respond", return_value="current"
        ), patch("evidence33.respond", return_value="previous"):
            app = Assistant(dict(profiles={"Default": ""}, index=False), Path(d) / "db")
            for prefix, answer in [
                ("/manualqa ", "current"),
                ("Army manual: ", "current"),
                ("/manualqa33 ", "previous"),
            ]:
                self.assertEqual(
                    app.ask(
                        prefix + "What is muscular strength?",
                        "a",
                        "Local tools",
                        "Default",
                    )[1],
                    answer,
                )

    def test_distinct_titles(self):
        docs = [
            ("Oak Valley", "Oak Valley is a city."),
            ("Oak", "Oak is a tree."),
            ("Lake Park", "Lake Park is a city."),
        ]
        self.assertEqual(
            set(links76.pick("Are Oak Valley and Lake Park cities?", docs)), {0, 2}
        )
