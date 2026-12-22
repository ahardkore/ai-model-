"""Headless local voice loop. Audio stays in RAM and is paused for playback."""
from cpu_policy import configure_cpu_threads
configure_cpu_threads()  # Before tools/assistant can import numerical backends.
from collections import deque
from contextlib import ExitStack, contextmanager
from array import array
import json
from pathlib import Path
import subprocess
import select
from peripheral_process import run as run_device, stop as stop_device
from time import monotonic
from tools import due_reminders


class Speech:
    """20 ms signed PCM frames, short pre-roll, trailing silence endpoint."""
    def __init__(self, threshold):
        self.threshold = threshold
        self.reset()

    def reset(self):
        self.before = deque(maxlen=12)
        self.frames = []
        self.silent = 0

    def feed(self, frame):
        samples = array('h', frame)
        active = sum(x*x for x in samples) >= len(samples)*self.threshold**2
        if not self.frames:
            self.before.append(frame)
            if active:
                self.frames.extend(self.before)
            return None
        self.frames.append(frame)
        self.silent = 0 if active else self.silent+1
        if self.silent>=35 or len(self.frames)>=750:
            audio = b''.join(self.frames)
            self.reset()
            return audio


class Wake:
    def __init__(self, phrase):
        self.phrase = phrase.strip().casefold()
        self.until = 0

    def accept(self, text, now):
        text = text.strip().casefold()
        if text==self.phrase:
            self.until = now+8
            return None
        if text.startswith(self.phrase+' '):
            text = text[len(self.phrase)+1:]
        elif now>=self.until:
            return None
        self.until = 0
        return text or None


@contextmanager
def microphone():
    proc = subprocess.Popen(['arecord','-q','-t','raw','-f','S16_LE','-c','1','-r','16000'],stdout=subprocess.PIPE)
    try:
        yield proc.stdout
    finally:
        try:
            stop_device(proc)
        finally:
            proc.stdout.close()


def play(message, options):
    print(message,flush=True)
    run_device(['espeak-ng','-v',options.get('voice','en-us'),'-s',str(options.get('speed',160)),
                    '-a',str(options.get('volume',100)),'--stdin'],input=message,text=True,timeout=min(300, 10+len(message)/5))


def run(config):
    from assistant import Assistant
    from worker import discover
    from vosk import Model, KaldiRecognizer
    discover(config)
    options = config.get('voice_service',{})
    session = options.get('session','default')
    bot = Assistant(config,'assistant.db')
    recognizer = KaldiRecognizer(Model(config['vosk']),16000)
    wake = Wake(options.get('wake','hey grove'))
    speech = Speech(options.get('threshold',350))
    announced = set()
    check = 0
    with ExitStack() as stack:
        led = button = None
        if options.get('button_pin') is not None:
            from gpiozero import Button
            button = stack.enter_context(Button(options['button_pin'],bounce_time=.1))
            def activate():
                wake.until = monotonic()+8
            button.when_pressed = activate
        if options.get('status_pin') is not None:
            from gpiozero import LED
            led = stack.enter_context(LED(options['status_pin']))
        while True:
            message = command = None
            speech.reset()
            with microphone() as audio:
                pending_audio = bytearray()
                frame_deadline = monotonic()+5
                while True:
                    remaining = frame_deadline-monotonic()
                    if remaining <= 0 or not select.select([audio], [], [], remaining)[0]:
                        raise RuntimeError('Microphone stalled; check the recording device')
                    chunk = audio.read1(640-len(pending_audio))
                    if not chunk:
                        raise RuntimeError('Microphone stream ended')
                    pending_audio.extend(chunk)
                    if len(pending_audio)<640:
                        continue
                    frame = bytes(pending_audio)
                    pending_audio.clear()
                    frame_deadline = monotonic()+5
                    now = monotonic()
                    if led is not None:
                        led.value = now<wake.until
                    if now>=check and not speech.frames:
                        check = now+10
                        due = set(due_reminders(bot.db,session))
                        new = due-announced
                        announced = due
                        if new:
                            message = 'Reminder. '+' . '.join(sorted(new))
                            break
                    utterance = speech.feed(frame)
                    if utterance:
                        recognizer.Reset()
                        recognizer.AcceptWaveform(utterance)
                        text = json.loads(recognizer.FinalResult()).get('text','')
                        if text:
                            command = wake.accept(text,now)
                            if command:
                                break
            if led is not None:
                led.on()
            if command:
                try:
                    _, message = bot.ask(command,session,options.get('model','Local tools'),options.get('profile','Default'))
                except (ValueError, KeyError) as exc:
                    message = str(exc)
            if config.get('speaker'):
                play(message,options)
            else:
                print(message,flush=True)
            if led is not None:
                led.off()


if __name__ == '__main__':
    cfg = json.loads(Path('settings.json').read_text())
    if not cfg.get('vosk'):
        raise SystemExit('Set vosk in settings.json to a local Vosk model directory')
    try:
        run(cfg)
    except KeyboardInterrupt:
        pass
