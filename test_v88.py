from unittest import TestCase
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
import json
from assistant import Assistant
from memory import history


class OllamaChat(TestCase):
    @patch("ollama88.HTTPConnection")
    def test_writing_output_budget(self, connect):
        import ollama88
        response = connect.return_value.getresponse.return_value
        response.status = 200
        response.readline.return_value = b'{"message":{"content":"A passage"},"done":true}\n'
        self.assertEqual(ollama88.complete('model', 'prompt', 'policy', [], max_tokens=512), 'A passage')
        payload = json.loads(connect.return_value.request.call_args.args[2])
        self.assertEqual(payload['options']['num_predict'], 512)
        self.assertEqual(payload['messages'][-1]['content'], 'prompt')

    @patch("ollama88.HTTPConnection")
    def test_chat(self, connect):
        with TemporaryDirectory() as d:
            app = Assistant(
                dict(
                    profiles={"Default": "Be concise."},
                    models={"Local Q": "ollama:example:8b"},
                    index=False,
                ),
                Path(d) / "db",
            )

            def ask(text):
                return app.ask(text, "one", "Local Q", "Default")

            ask("Who wrote Pride and Prejudice?")
            connect.assert_not_called()
            response = connect.return_value.getresponse.return_value
            response.status = 200
            response.readline.return_value = b'{"message":{"content":"Example answer"},"done":true}\n'
            self.assertEqual(
                ask("Explain dramatic irony."), ("Local Q", "Example answer")
            )
            method, url, body, _ = connect.return_value.request.call_args.args
            payload = json.loads(body)
            self.assertEqual(
                (method, url, payload["model"]), ("POST", "/api/chat", "example:8b")
            )
            self.assertEqual(
                [m["role"] for m in payload["messages"]],
                ["system", "user", "assistant", "user"],
            )
            self.assertEqual(history(app.db, "one")[0][1], "Example answer")
            response.status = 404
            response.read.return_value = b'{"error":"missing model"}'
            with self.assertRaisesRegex(ValueError, "missing model"):
                ask("Explain free verse.")
            self.assertEqual(len(history(app.db, "one")), 2)
