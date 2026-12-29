"""Dependency-free WAV tone synthesis (foundation audit #107).

``build_wav`` renders a bounded sequence of notes/rests into a 16-bit
mono WAV via the stdlib ``wave`` module — sine or square tones at a
given frequency/volume, or silence. ``write_wav`` writes mode 0600.
This is parameter synthesis (data files for the owner's own players and
`listen` pipeline), not audio processing of existing recordings and not
speech synthesis (built-in TTS voices remain that side).
"""
import hashlib
import io
import math
import os
from pathlib import Path
import struct
import wave

SAMPLE_RATES = (8000, 16000, 22050, 44100)
MAX_NOTES = 1000
MAX_SECONDS = 60.0
MAX_FREQUENCY = 20000.0
_WAVES = ('sine', 'square')


def _number(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError('%s must be a number.' % name)
    number = float(value)
    if not math.isfinite(number):
        raise ValueError('%s must be finite.' % name)
    return number


def _checked_notes(notes):
    if isinstance(notes, (str, bytes)) or not isinstance(notes, (list, tuple)):
        raise ValueError('Notes must be a list.')
    if not 1 <= len(notes) <= MAX_NOTES:
        raise ValueError('A track needs 1 to %d notes.' % MAX_NOTES)
    checked = []
    total = 0.0
    for note in notes:
        if isinstance(note, bool) or not isinstance(note, dict):
            raise ValueError('Each note must be an object.')
        duration = _number(note.get('duration', 0.5), 'duration')
        if not 0 < duration <= 10:
            raise ValueError('Note duration must be between 0 and 10 seconds.')
        total += duration
        if total > MAX_SECONDS:
            raise ValueError('Track exceeds the %g-second limit.' % MAX_SECONDS)
        if note.get('rest'):
            checked.append((0.0, duration, 'sine', 0.0))
            continue
        frequency = _number(note.get('freq', 440), 'freq')
        if not 0 < frequency <= MAX_FREQUENCY:
            raise ValueError('Note frequency must be between 0 and %g Hz.' % MAX_FREQUENCY)
        waveform = note.get('wave', 'sine')
        if waveform not in _WAVES:
            raise ValueError("Wave must be 'sine' or 'square'.")
        volume = _number(note.get('volume', 0.5), 'volume')
        if not 0 <= volume <= 1:
            raise ValueError('Note volume must be between 0 and 1.')
        checked.append((frequency, duration, waveform, volume))
    return checked, total


def build_wav(notes, sample_rate=8000):
    """Render notes ([{freq, duration, wave, volume} | {rest, duration}]) to WAV bytes."""
    if isinstance(sample_rate, bool) or not isinstance(sample_rate, int) \
            or sample_rate not in SAMPLE_RATES:
        raise ValueError('Sample rate must be one of %s.' % (SAMPLE_RATES,))
    checked, _total = _checked_notes(notes)
    frames = bytearray()
    for frequency, duration, waveform, volume in checked:
        count = int(round(duration * sample_rate))
        for index in range(count):
            if frequency == 0 or volume == 0:
                value = 0.0
            else:
                phase = 2 * math.pi * frequency * index / sample_rate
                value = math.sin(phase)
                if waveform == 'square':
                    value = 1.0 if value >= 0 else -1.0
                value *= volume
            frames += struct.pack('<h', int(max(-1.0, min(1.0, value)) * 32767))
    buffer = io.BytesIO()
    with wave.open(buffer, 'wb') as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(sample_rate)
        out.writeframes(bytes(frames))
    return buffer.getvalue()


def _write_private(target,data):
    fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as stream:
        stream.write(data)
    try:os.chmod(target,0o600)
    except OSError:pass


def write_wav(path, notes, sample_rate=8000):
    """Write a synthesized WAV to path (mode 0600) and return its record."""
    data = build_wav(notes, sample_rate)
    _checked, total = _checked_notes(notes)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    _write_private(target,data)
    return dict(name=target.name, size=len(data),
                sha256=hashlib.sha256(data).hexdigest(),
                seconds=round(total, 3), sample_rate=sample_rate)
