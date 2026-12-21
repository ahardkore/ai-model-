import sys
import tempfile
import unittest
from pathlib import Path

import kokoro_voice


class FakeTts:
    sample_rate = 8000

    def __init__(self):
        self.calls = []

    def generate(self, text, sid=0, speed=1.0):
        self.calls.append((text, sid, speed))

        class Audio:
            samples = [0.0, 0.5, -0.5, 2.0, -2.0]
            sample_rate = 8000
        return Audio()


class KokoroVoiceTests(unittest.TestCase):
    def test_pcm_is_16_bit_and_clamped(self):
        data = kokoro_voice.pcm16([0.0, 0.5, -0.5, 2.0, -2.0])
        self.assertEqual(len(data), 10)
        import array
        values = array.array('h')
        values.frombytes(data)
        self.assertEqual(list(values), [0, 16383, -16383, 32767, -32768])

    def test_speaker_sends_audio_to_the_player(self):
        tmp = tempfile.NamedTemporaryFile(delete=False)
        tmp.close()
        player = [sys.executable, '-c',
                  f'import sys; open({tmp.name!r}, "wb").write(sys.stdin.buffer.read())']
        tts = FakeTts()
        speak = kokoro_voice.make_speaker(tts=tts, player=player)
        speak('Hello there.')
        self.assertEqual(tts.calls, [('Hello there.', 0, 1.0)])
        self.assertEqual(Path(tmp.name).read_bytes(), kokoro_voice.pcm16([0.0, 0.5, -0.5, 2.0, -2.0]))
        Path(tmp.name).unlink()

    def test_player_failure_is_raised(self):
        speak = kokoro_voice.make_speaker(tts=FakeTts(), player=[sys.executable, '-c', 'import sys; sys.exit(3)'])
        with self.assertRaises(RuntimeError):
            speak('x')

    def test_missing_model_is_not_available(self):
        with tempfile.TemporaryDirectory() as empty:
            self.assertFalse(kokoro_voice.available(empty))


def _engine_ready():
    try:
        import sherpa_onnx  # noqa: F401
    except ImportError:
        return False
    return kokoro_voice.available()


@unittest.skipUnless(_engine_ready(), 'Kokoro model or sherpa-onnx not installed')
class KokoroModelTests(unittest.TestCase):
    def test_real_model_makes_speech(self):
        tts = kokoro_voice.load()
        audio = tts.generate('This is a short test.', sid=0, speed=1.0)
        self.assertGreater(len(audio.samples), audio.sample_rate // 2)


if __name__ == '__main__':
    unittest.main()
