"""Voice question endpointing: stop at the speaker's pause, not after a fixed window.

Streams are synthetic 16 kHz PCM (silence, and a square wave well above the
speech threshold), so the byte counts are exact. Run with:

    python -m unittest tests.test_voice_endpoint -v
"""
import io
import json
import unittest
from unittest.mock import patch

import devices

RATE = devices.SAMPLE_RATE
CHUNK = RATE * 2 * devices.CHUNK_MS // 1000  # bytes per 100 ms chunk


def _seconds(amount, loud):
    samples = int(RATE * amount)
    if not loud:
        return b'\x00\x00' * samples
    block = (8000).to_bytes(2, 'little', signed=True) + (-8000).to_bytes(2, 'little', signed=True)
    return block * (samples // 2)


class Endpointing(unittest.TestCase):

    def test_capture_stops_after_the_speaker_pauses(self):
        stream = io.BytesIO(_seconds(0.5, False) + _seconds(1.0, True) + _seconds(3.0, False))
        audio = devices.capture_until_silence(stream)
        # 5 leading silent chunks, 10 speech chunks, then 20 quiet chunks (2.0 s) end it.
        self.assertEqual(len(audio), (5 + 10 + 20) * CHUNK)
        self.assertEqual(stream.tell(), (5 + 10 + 20) * CHUNK)

    def test_silence_only_returns_nothing_at_the_wait_limit(self):
        stream = io.BytesIO(_seconds(10.0, False))
        self.assertEqual(devices.capture_until_silence(stream), b'')
        self.assertEqual(stream.tell(), int(devices.MAX_WAIT_SECONDS * 10) * CHUNK)

    def test_silence_before_speech_does_not_use_up_the_question(self):
        stream = io.BytesIO(_seconds(4.0, False) + _seconds(2.5, True) + _seconds(3.0, False))
        audio = devices.capture_until_silence(stream)
        speech = sum(1 for i in range(0, len(audio), CHUNK) if devices._peak(audio[i:i + CHUNK]) >= devices.SPEECH_PEAK)
        self.assertEqual(speech, 25)  # all 2.5 s of speech, not 1.0 s

    def test_one_loud_chunk_is_not_speech(self):
        stream = io.BytesIO(_seconds(1.0, False) + _seconds(0.1, True) + _seconds(9.0, False))
        self.assertEqual(devices.capture_until_silence(stream), b'')

    def test_continuous_speech_is_capped_at_the_existing_five_seconds(self):
        stream = io.BytesIO(_seconds(20.0, True))
        audio = devices.capture_until_silence(stream)
        self.assertEqual(devices.MAX_QUESTION_SECONDS, 5.0)
        self.assertEqual(len(audio), 50 * CHUNK)

    def test_a_pause_shorter_than_the_limit_does_not_end_the_question(self):
        stream = io.BytesIO(_seconds(1.0, True) + _seconds(0.6, False) + _seconds(1.0, True)
                            + _seconds(3.0, False))
        audio = devices.capture_until_silence(stream)
        self.assertEqual(len(audio), (10 + 6 + 10 + 20) * CHUNK)

    def test_an_odd_trailing_byte_is_ignored(self):
        self.assertEqual(devices._peak(b'\x00\x80\x01'), 32768)
        self.assertEqual(devices._peak(b'\x01'), 0)


class ListenUntilSilence(unittest.TestCase):

    class FakeProcess:
        def __init__(self, data):
            self.stdout = io.BytesIO(data)

    class FakeRecognizer:
        def __init__(self, text):
            self.text = text
            self.heard = None

        def AcceptWaveform(self, audio):
            self.heard = audio

        def FinalResult(self):
            return json.dumps({'text': self.text})

    def test_returns_the_recognized_text_and_stops_the_recorder(self):
        recognizer = self.FakeRecognizer('  turn on the light ')
        process = self.FakeProcess(_seconds(0.3, True) + _seconds(3.0, False))
        with patch.object(devices, '_recognizer', return_value=recognizer), \
                patch.object(devices.subprocess, 'Popen', return_value=process) as popen, \
                patch.object(devices, 'stop') as stop:
            text = devices.listen_until_silence('/models/vosk')
        self.assertEqual(text, 'turn on the light')
        self.assertTrue(recognizer.heard)
        self.assertNotIn('-d', popen.call_args.args[0])  # no fixed duration any more
        stop.assert_called_once_with(popen.return_value)

    def test_silence_is_reported_as_no_speech(self):
        recognizer = self.FakeRecognizer('')
        with patch.object(devices, '_recognizer', return_value=recognizer), \
                patch.object(devices.subprocess, 'Popen', return_value=self.FakeProcess(_seconds(8.0, False))), \
                patch.object(devices, 'stop'):
            with self.assertRaisesRegex(ValueError, 'No speech recognized'):
                devices.listen_until_silence('/models/vosk')

    def test_a_missing_recorder_is_a_clear_error(self):
        with patch.object(devices, '_recognizer', return_value=self.FakeRecognizer('x')), \
                patch.object(devices.subprocess, 'Popen', side_effect=FileNotFoundError('arecord')):
            with self.assertRaisesRegex(ValueError, 'arecord failed'):
                devices.listen_until_silence('/models/vosk')


if __name__ == '__main__':
    unittest.main()
