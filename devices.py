"""One-shot offline Raspberry Pi peripherals."""
import json
import subprocess


def listen(model, seconds):
    from vosk import Model, KaldiRecognizer
    recognizer = KaldiRecognizer(Model(str(model)), 16000)
    audio = subprocess.check_output(['arecord','-q','-d',str(seconds),'-t','raw',
                                     '-f','S16_LE','-c','1','-r','16000'])
    recognizer.AcceptWaveform(audio)
    text = json.loads(recognizer.FinalResult())['text'].strip()
    if not text:
        raise ValueError('No speech recognized')
    return text


def speak(text):
    subprocess.run(['espeak-ng', '--stdin'], input=text, text=True, check=True)


def capture(path):
    subprocess.run(['rpicam-still','--nopreview','--timeout','1000','--output',str(path)], check=True)
