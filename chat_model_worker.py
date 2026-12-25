"""Watchdog-managed optional model pull."""
import json
from pathlib import Path
import sys
import os
import time
from chat_model_setup import MODEL_DISK, pull
import grove_ollama


class Progress:
    """Best-effort atomic status without exposing filesystem paths or model data."""
    def __init__(self, path):
        self.path = Path(path)
        self.phase = None
        self.last = 0

    def __call__(self, phase, completed=None, total=None):
        now = time.monotonic()
        if phase == self.phase and now - self.last < 0.5:
            return
        self.phase, self.last = phase, now
        data = {'phase': phase}
        if completed is not None and total is not None:
            data.update(completed=completed, total=total)
        temporary = self.path.with_name('progress.tmp')
        try:
            temporary.write_text(json.dumps(data), encoding='utf8')
            os.replace(temporary, self.path)
        except OSError:
            pass


def main():
    result, root, model = sys.argv[1:]
    progress = Progress(Path(result).with_name('progress.json'))
    try:
        if model not in MODEL_DISK:
            raise ValueError('Choose a supported model size.')
        if grove_ollama.healthy():
            progress('runtime_ready')
        else:
            grove_ollama.install(root, progress, model_gib=MODEL_DISK[model])
            progress('starting_runtime')
        grove_ollama.ensure(root)
        data = pull(model, root, progress)
    except Exception as error:
        data = {'error': str(error) or type(error).__name__}
    finally:
        grove_ollama.stop()
    Path(result).write_text(json.dumps(data), encoding='utf8')


if __name__ == '__main__':
    main()
