"""Kokoro speech for reading aloud, through sherpa-onnx.

The model folder is data/voice-models/kokoro-int8-en-v0_19 (gitignored). It holds the model, the voices, the
tokens, the espeak data and the English lexicon. make_speaker() returns a function that speaks one passage: it
synthesises the text and plays the raw audio with aplay. If the engine or the model is missing, the caller
falls back to the older speaker.
"""
import subprocess
from pathlib import Path

MODEL_DIR = Path(__file__).resolve().parent.parent / 'data' / 'voice-models' / 'kokoro-int8-en-v0_19'
PLAYER = ['aplay', '-q', '-t', 'raw', '-f', 'S16_LE', '-c', '1']


def available(model_dir=MODEL_DIR):
    needed = ['model.int8.onnx', 'voices.bin', 'tokens.txt', 'lexicon-en-us.txt', 'espeak-ng-data']
    return all((Path(model_dir) / name).exists() for name in needed)


def load(model_dir=MODEL_DIR, threads=2):
    import sherpa_onnx
    model = Path(model_dir)
    config = sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(
        kokoro=sherpa_onnx.OfflineTtsKokoroModelConfig(
            model=str(model / 'model.int8.onnx'), voices=str(model / 'voices.bin'),
            tokens=str(model / 'tokens.txt'), data_dir=str(model / 'espeak-ng-data'),
            lexicon=str(model / 'lexicon-en-us.txt')),
        num_threads=threads))
    return sherpa_onnx.OfflineTts(config)


def pcm16(samples):
    """Float samples in -1..1 to little-endian 16-bit PCM bytes."""
    import array
    values = array.array('h', (max(-32768, min(32767, int(x * 32767))) for x in samples))
    return values.tobytes()


def make_speaker(model_dir=MODEL_DIR, sid=0, speed=1.0, player=PLAYER, tts=None):
    """A speaker for read_aloud: speak(text) synthesises and plays one passage, and blocks until it has finished."""
    tts = tts or load(model_dir)

    def speak(text):
        audio = tts.generate(text, sid=sid, speed=speed)
        process = subprocess.Popen(list(player) + ['-r', str(audio.sample_rate)], stdin=subprocess.PIPE)
        process.communicate(pcm16(audio.samples))
        if process.returncode:
            raise RuntimeError(f'audio player exited with {process.returncode}')
    return speak
