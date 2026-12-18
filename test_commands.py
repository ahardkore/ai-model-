import unittest
import json
from pathlib import Path
from pi_ai import predict, classify
from train import train


class Commands(unittest.TestCase):
    def test_predictions(self):
        data = json.loads(Path(__file__).with_name('commands.json').read_text())
        classes = json.loads(json.dumps(train(data)))['classes']
        for text, label in [('LIGHTS ON!', 'lights_on'), ('please switch off the lights', 'lights_off'),
                            ('tell me the current time', 'time'), ('banana', 'unknown'), ('', 'unknown')]:
            with self.subTest(text=text):
                self.assertEqual(predict(text, classes)['intent'], label)
                self.assertEqual(classify(text, data)['intent'], label)

    def test_tie(self):
        model = train({'a': ['same'], 'b': ['same']})
        self.assertEqual(predict('same', model['classes'])['intent'], 'unknown')

    def test_invalid(self):
        with self.assertRaises(ValueError):
            train({'a': [], 'b': ['ok']})
