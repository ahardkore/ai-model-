"""Local resident Grove decoder. One synchronous request at a time."""
from pathlib import Path
import os
import struct
import subprocess


def discover(config, directory=Path('models')):
    if directory==Path('models'):
        from qwen09 import register
        register(config)
        import teacher11
        teacher11.register(config)
        import equation41
        if equation41.MODEL.is_file():
            config["models"].setdefault(equation41.NAME, str(equation41.MODEL))
    for path in sorted(directory.glob('*.grove')):
        config['models'].setdefault('Native · '+path.stem, str(path))


class Worker:
    def __init__(self, model, count=64, executable=None, stats=False):
        binary = executable or Path(__file__).resolve().with_name('grove')
        self.count = count
        self.token_probability = None
        with Path(model).open('rb') as stream:
            stream.seek(28)  # GROVE header: magic and five uint32 fields before context
            self.context, = struct.unpack('<I', stream.read(4))
        self.proc = subprocess.Popen([str(binary), str(model), '--worker', str(count)],
                                     env=dict(os.environ,GROVE_TOKEN_STATS="1") if stats else None,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        try:
            self.chars = self._read()
            self.chat = self.chars=='\0chat'
            self.byte = self.chat or self.chars=='\0byte' 
        except Exception:
            self.close()
            raise

    def _read(self):
        header = self.proc.stdout.read(4)
        if len(header) != 4:
            raise RuntimeError('Native worker exited; check the model and rebuild grove')
        size, = struct.unpack('<I', header)
        data = self.proc.stdout.read(size)
        if len(data) != size:
            raise RuntimeError('Incomplete native response')
        return data.decode('utf8')

    def generate(self, prompt, length):
        if length != self.count:
            raise ValueError('Worker generation length is fixed at startup')
        data = prompt.encode('utf8')
        self.proc.stdin.write(struct.pack('<I', len(data))+data)
        self.proc.stdin.flush()
        frame = self._read()
        self.token_probability = None
        if frame.startswith('='):
            score, _, answer = frame[1:].partition('\n')
            value = float(score)
            if 0 <= value <= 1:
                self.token_probability = value
            return prompt + answer
        if not frame.startswith('+'):
            raise ValueError(frame[1:])
        return prompt + frame[1:]

    def close(self):
        self.proc.stdin.close()
        self.proc.stdout.close()
        self.proc.wait()
