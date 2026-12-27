"""Local resident Grove decoder. One synchronous request at a time."""
from pathlib import Path
import os
import struct
import math
import select
import threading
import time
import subprocess

import pi_zero

# Win32 select() only covers sockets, so the decoder's pipes are driven with
# blocking calls under a watchdog timer instead (see Worker._watchdog).
WINDOWS = os.name == 'nt'
BINARY_NAME = 'grove.exe' if WINDOWS else 'grove'
CREATE_NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def discover(config, directory=Path('models')):
    """Register every usable local model, filtered by the active profile."""
    if directory==Path('models'):
        from qwen09 import register
        register(config)
        import teacher11
        teacher11.register(config)
        import equation41
        if equation41.MODEL.is_file():
            config["models"].setdefault(equation41.NAME, str(equation41.MODEL))
    restrict = pi_zero.enabled()
    for path in sorted(directory.glob('*.grove')):
        if restrict:
            try:
                size = path.stat().st_size
            except OSError:
                continue  # A broken link must not abort discovery.
            if not pi_zero.model_allowed(path, size):
                continue  # Too heavy for the Pi Zero W profile.
        config['models'].setdefault('Native · '+path.stem, str(path))


class Worker:
    def __init__(self, model, count=64, executable=None, stats=False, timeout=120):
        binary = executable or Path(__file__).resolve().with_name(BINARY_NAME)
        if not Path(binary).is_file():
            # Without this the first chat request fails with "[Errno 2] No such
            # file or directory: ...", which says nothing about what to do.
            raise FileNotFoundError(
                'The native decoder is missing (' + str(binary) + '). Reinstall Grove to restore it; '
                'on a Pi Zero W use ./install-zero-w.sh, on 64-bit Raspberry Pi OS ./install.sh.')
        self.count = count
        self.timeout = timeout
        self.closed = False
        self.token_probability = None
        with Path(model).open('rb') as stream:
            stream.seek(28)  # GROVE header: magic and five uint32 fields before context
            self.context, = struct.unpack('<I', stream.read(4))
        self.proc = subprocess.Popen([str(binary), str(model), '--worker', str(count)],
                                     env=dict(os.environ,GROVE_TOKEN_STATS="1") if stats else None,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     creationflags=CREATE_NO_WINDOW)
        try:
            self.chars = self._read()
            self.chat = self.chars=='\0chat'
            self.byte = self.chat or self.chars=='\0byte' 
        except Exception:
            self.close()
            raise

    def _watchdog(self, seconds):
        """Kill a wedged decoder so blocking pipe I/O cannot hang (Windows has no select)."""
        timer = threading.Timer(seconds, self._terminate)
        timer.daemon = True
        timer.start()
        return timer

    def _terminate(self):
        try:
            self.proc.kill()
        except OSError:
            pass

    def _read_exact_blocking(self, size):
        chunks = []
        while size:
            data = os.read(self.proc.stdout.fileno(), size)
            if not data:
                raise RuntimeError('Native worker exited or sent an incomplete response')
            chunks.append(data)
            size -= len(data)
        return b''.join(chunks)

    def _read(self):
        deadline = time.monotonic() + self.timeout
        def read_exact(size):
            chunks = []
            while size:
                remaining = deadline - time.monotonic()
                if WINDOWS:
                    if remaining <= 0:
                        raise TimeoutError('Native worker response timed out')
                    timer = self._watchdog(remaining)
                    try:
                        chunks.append(self._read_exact_blocking(size))
                    finally:
                        timer.cancel()
                    size = 0
                    continue
                if remaining <= 0 or not select.select([self.proc.stdout], [], [], remaining)[0]:
                    raise TimeoutError('Native worker response timed out')
                data = os.read(self.proc.stdout.fileno(), size)
                if not data:
                    raise RuntimeError('Native worker exited or sent an incomplete response')
                chunks.append(data)
                size -= len(data)
            return b''.join(chunks)
        size, = struct.unpack('<I', read_exact(4))
        if size > 16 * 1024 * 1024:
            raise ValueError('Native worker response exceeds frame limit')
        return read_exact(size).decode('utf8')

    def _write(self, data):
        fd = self.proc.stdin.fileno()
        if WINDOWS:
            # Blocking pipe write; the watchdog kills a decoder that stops reading.
            timer = self._watchdog(self.timeout)
            try:
                view = memoryview(data)
                while view:
                    written = os.write(fd, view)
                    if not written:
                        raise RuntimeError('Native worker stopped accepting requests')
                    view = view[written:]
            finally:
                timer.cancel()
            return
        deadline = time.monotonic() + self.timeout
        os.set_blocking(fd, False)
        view = memoryview(data)
        while view:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([], [fd], [], remaining)[1]:
                raise TimeoutError('Native worker request timed out')
            try:
                written = os.write(fd, view)
            except BlockingIOError:
                continue
            if not written:
                raise RuntimeError('Native worker stopped accepting requests')
            view = view[written:]

    def generate(self, prompt, length):
        self.token_probability = None
        if self.closed:
            raise RuntimeError('Native worker stopped; retry to reload the model')
        if length != self.count:
            raise ValueError('Worker generation length is fixed at startup')
        data = prompt.encode('utf8')
        if len(data) > 16 * 1024 * 1024:
            raise ValueError('Native worker request exceeds frame limit')
        try:
            self._write(struct.pack('<I', len(data)) + data)
            frame = self._read()
        except (OSError, TimeoutError, RuntimeError, ValueError):
            # An incomplete frame leaves the stream unusable. Never reuse it.
            self.close()
            raise
        self.token_probability = None
        # A complete error frame is an application rejection, not stream damage.
        if frame.startswith('-'):
            raise ValueError(frame[1:] or 'Native worker rejected the request')
        try:
            if frame.startswith('='):
                score, separator, answer = frame[1:].partition('\n')
                if not separator:
                    raise ValueError('Native worker statistics frame has no separator')
                value = float(score)
                if not math.isfinite(value) or (value != -1 and not 0 <= value <= 1):
                    raise ValueError('Native worker returned invalid token statistics')
                self.token_probability = value if value >= 0 else None
                return prompt + answer
            if not frame.startswith('+'):
                raise ValueError('Native worker returned an unknown response type')
            return prompt + frame[1:]
        except (ValueError, TypeError):
            self.close()
            raise

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.proc.stdin.close()
        self.proc.stdout.close()
        try:
            self.proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=2)
