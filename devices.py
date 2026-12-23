"""One-shot offline Raspberry Pi peripherals."""
import json
import os
from functools import lru_cache
from pathlib import Path
from threading import Lock
import subprocess
from peripheral_process import run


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


def speak(text):
    run(['espeak-ng', '--stdin'], timeout=min(300, 10+len(text)/5), input=text, text=True)


def capture(path):
    run(['rpicam-still','--nopreview','--timeout','1000','--output',str(path)], timeout=15)
