"""The real openWakeWord and ONNX Runtime path, on synthetic fixture models.

Skipped unless the optional libraries from requirements-wakeword.txt are
installed. The fixtures in tests/fixtures/wake_word/ are not wake-word models:
the "always" model scores high and the "never" model scores low by
construction. So this checks the call path, frame size, warm-up and threshold
handling. It says nothing about real detection accuracy, which needs real
models and a recorded corpus.

    python -m pip install -r requirements-wakeword.txt
    python -m unittest tests.test_wake_word_runtime -v
"""
import importlib.util
import unittest
from pathlib import Path

import wake_word
from wake_word import ERROR, FRAME_BYTES, Listener, load_config

FIXTURES = Path(__file__).resolve().parent / 'fixtures' / 'wake_word'
INSTALLED = all(importlib.util.find_spec(name) is not None
                for name in ('openwakeword', 'onnxruntime', 'numpy', 'scipy', 'sklearn'))


class FixtureSource:
    """Plays a fixed number of silent frames, then ends the stream."""

    def __init__(self, frame_count):
        self._remaining = frame_count
        self.closed = False

    def read(self):
        if self._remaining <= 0:
            return b''
        self._remaining -= 1
        return bytes(FRAME_BYTES)

    def close(self):
        self.closed = True


@unittest.skipUnless(INSTALLED, 'install requirements-wakeword.txt to run the runtime check')
class OpenWakeWordRuntimeTest(unittest.TestCase):

    def config(self, model):
        return load_config({'wake_word': {
            'enabled': True, 'accept_licence': True, 'model': model,
            'melspectrogram': 'synthetic_melspectrogram.onnx',
            'embedding': 'synthetic_embedding.onnx', 'threshold': 0.5}}, root=FIXTURES)

    def test_the_always_fixture_scores_high_after_warm_up(self):
        detector = wake_word.OpenWakeWordDetector(self.config('synthetic_always.onnx'))
        scores = [detector.score(bytes(FRAME_BYTES)) for _ in range(12)]
        self.assertEqual(scores[0], 0.0, 'the first frames are zero while the library warms up')
        self.assertGreater(max(scores), 0.9)
        detector.close()

    def test_the_never_fixture_stays_low(self):
        detector = wake_word.OpenWakeWordDetector(self.config('synthetic_never.onnx'))
        scores = [detector.score(bytes(FRAME_BYTES)) for _ in range(12)]
        self.assertLess(max(scores), 0.1)
        detector.close()

    def test_the_listener_triggers_once_and_releases_the_microphone_first(self):
        seen = {}
        sources = []

        def open_source():
            source = FixtureSource(40)
            sources.append(source)
            return source

        def on_trigger():
            seen['mic_closed_first'] = sources[-1].closed
            return {'text': 'synthetic'}

        listener = Listener(self.config('synthetic_always.onnx'), on_trigger=on_trigger,
                            open_source=open_source, clock=lambda: 0.0)
        listener.start()
        self.assertTrue(listener.wait(20), 'the listener did not finish')
        status = listener.status()
        self.assertEqual(status['triggers'], 1, 'a fixed clock holds the cooldown, so one trigger')
        self.assertTrue(seen.get('mic_closed_first'))
        self.assertEqual(status['last']['text'], 'synthetic')
        # The fixture stream then ends while the microphone is open, which is a fault.
        self.assertEqual(status['state'], ERROR)
        self.assertIn('microphone stopped', status['reason'])

    def test_the_never_fixture_never_triggers(self):
        listener = Listener(self.config('synthetic_never.onnx'), on_trigger=lambda: self.fail('triggered'),
                            open_source=lambda: FixtureSource(60))
        listener.start()
        self.assertTrue(listener.wait(20))
        self.assertEqual(listener.status()['triggers'], 0)


if __name__ == '__main__':
    unittest.main()
