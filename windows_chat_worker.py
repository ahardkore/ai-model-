"""Windows setup worker; runs only after assignment to a Windows job."""
import json
from pathlib import Path
import sys
import time
from windows_job import wait_for_authorization


class Progress:
    def __init__(self, path):
        self.path, self.phase, self.last = Path(path), None, 0

    def __call__(self, phase, completed=None, total=None):
        now = time.monotonic()
        if phase == self.phase and now - self.last < .5:
            return
        self.phase, self.last = phase, now
        data = {'phase': phase}
        if completed is not None and total is not None:
            data.update(completed=completed, total=total)
        temp = self.path.with_name('progress.tmp')
        try:
            temp.write_text(json.dumps(data), encoding='utf8')
            temp.replace(self.path)
        except OSError:
            pass


def main():
    wait_for_authorization()
    import windows_ollama
    from chat_model_setup import pull
    result, root, model = sys.argv[1:]
    progress = Progress(Path(result).with_name('progress.json'))
    proc = None
    try:
        windows_ollama.install(root, progress)
        progress('starting_runtime')
        proc = windows_ollama.serve_child(root)
        data = pull(model, root, progress)
    except Exception as error:
        data = {'error': str(error) or type(error).__name__}
    finally:
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
                proc.wait()
    Path(result).write_text(json.dumps(data), encoding='utf8')


if __name__ == '__main__':
    main()
