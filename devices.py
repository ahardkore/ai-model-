"""One-shot offline Raspberry Pi peripherals."""
import json
import os
from functools import lru_cache
from pathlib import Path
from threading import Lock
import subprocess
from peripheral_process import run, stop


_speech_lock = Lock()


@lru_cache(maxsize=1)
def _speech_model(path):
    # Retain one model, not recognition state or audio; restart to pick up
    # changed model files, or call release_speech_model() while idle.
    from vosk import Model
    return Model(path)


def release_speech_model():
    with _speech_lock:
        _speech_model.cache_clear()


def listen(model, seconds):
    from vosk import KaldiRecognizer
    with _speech_lock:
        path = str(Path(model).resolve())
        if os.environ.get('GROVE_SPEECH_CACHE', '1') == '0':
            _speech_model.cache_clear()
            from vosk import Model
            loaded = Model(path)
        else:
            loaded = _speech_model(path)
        recognizer = KaldiRecognizer(loaded, 16000)
    audio = run(['arecord','-q','-d',str(seconds),'-t','raw',
                                     '-f','S16_LE','-c','1','-r','16000'], timeout=max(1, float(seconds))+5, stdout=subprocess.PIPE).stdout
    recognizer.AcceptWaveform(audio)
    text = json.loads(recognizer.FinalResult())['text'].strip()
    if not text:
        raise ValueError('No speech recognized')
    return text


# Endpointing for the voice question: stop when the speaker stops, not after a
# fixed window. Thresholds are peak amplitudes of 16-bit PCM and need tuning
# per microphone; the defaults suit a typical USB or HAT microphone at room level.
SAMPLE_RATE = 16000
CHUNK_MS = 100
SPEECH_PEAK = 1000
SILENCE_SECONDS = 2.0
MAX_QUESTION_SECONDS = 5.0  # the existing fixed window is kept as the hard cap
MAX_WAIT_SECONDS = 8.0  # how long to wait for speech to start before giving up
ONSET_CHUNKS = 2  # consecutive loud chunks that start a question; one click is not speech


def _peak(chunk):
    from array import array
    samples = array('h')
    samples.frombytes(chunk[:len(chunk) - len(chunk) % 2])
    return max((abs(value) for value in samples), default=0)


def capture_until_silence(stream, *, max_seconds=MAX_QUESTION_SECONDS,
                          wait_seconds=MAX_WAIT_SECONDS, silence_seconds=SILENCE_SECONDS,
                          threshold=SPEECH_PEAK, chunk_ms=CHUNK_MS, sample_rate=SAMPLE_RATE,
                          onset_chunks=ONSET_CHUNKS):
    """Read raw signed 16-bit mono PCM until the question has ended.

    Two separate limits apply. Waiting for speech is bounded by ``wait_seconds``.
    Once speech has started (``onset_chunks`` consecutive chunks at or above
    ``threshold``), the question ends after ``silence_seconds`` of quiet or
    ``max_seconds`` from the onset, whichever comes first. Silence before speech
    does not use up the question's time. Returns all bytes read, from the start
    of the wait, or b'' when no speech started.
    """
    chunk_bytes = sample_rate * 2 * chunk_ms // 1000
    wait_chunks = max(1, int(wait_seconds * 1000 / chunk_ms))
    speech_chunks = max(1, int(max_seconds * 1000 / chunk_ms))
    silent_limit = max(1, int(silence_seconds * 1000 / chunk_ms))
    audio = bytearray()
    loud_run = 0
    for _ in range(wait_chunks):
        chunk = stream.read(chunk_bytes)
        if not chunk:
            return b''
        audio += chunk
        loud_run = loud_run + 1 if _peak(chunk) >= threshold else 0
        if loud_run >= onset_chunks:
            break
    else:
        return b''
    quiet = 0
    for _ in range(max(0, speech_chunks - onset_chunks)):
        chunk = stream.read(chunk_bytes)
        if not chunk:
            break
        audio += chunk
        if _peak(chunk) >= threshold:
            quiet = 0
        else:
            quiet += 1
            if quiet >= silent_limit:
                break
    return bytes(audio)


def _recognizer(model):
    from vosk import KaldiRecognizer
    with _speech_lock:
        path = str(Path(model).resolve())
        if os.environ.get('GROVE_SPEECH_CACHE', '1') == '0':
            _speech_model.cache_clear()
            from vosk import Model
            loaded = Model(path)
        else:
            loaded = _speech_model(path)
        return KaldiRecognizer(loaded, SAMPLE_RATE)


def listen_until_silence(model, **limits):
    """Record one spoken question and return its text; stops at the speaker's pause."""
    recognizer = _recognizer(model)
    try:
        process = subprocess.Popen(['arecord', '-q', '-t', 'raw', '-f', 'S16_LE',
                                    '-c', '1', '-r', str(SAMPLE_RATE)],
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except OSError as error:
        raise ValueError('arecord failed or timed out; check the device and permissions') from error
    try:
        audio = capture_until_silence(process.stdout, **limits)
    finally:
        stop(process)
        process.stdout.close()
    recognizer.AcceptWaveform(audio)
    text = json.loads(recognizer.FinalResult())['text'].strip()
    if not text:
        raise ValueError('No speech recognized')
    return text


def speak(text):
    run(['espeak-ng', '--stdin'], timeout=min(300, 10+len(text)/5), input=text, text=True)


def capture(path):
    run(['rpicam-still','--nopreview','--timeout','1000','--output',str(path)], timeout=15)
