"""Bounded, atomic Studio progress snapshots; logs remain the source of errors."""
from collections import deque
import json
import math
from pathlib import Path
import re
import tempfile
import warnings

LIMIT = 32768
_METRIC = re.compile(r'^step (\d+): training loss ([\d.]+)(?: validation loss ([\d.]+))?')


class ProgressOutput:
    """Forward stdout unchanged and publish at existing metric/early-stop lines."""
    def __init__(self, output, path):
        self.output, self.path = output, Path(path)
        self.losses, self.validation = deque(maxlen=100), deque(maxlen=100)
        self.pending = ''
        self.disabled = False

    def __getattr__(self, name):
        return getattr(self.output, name)

    def write(self, text):
        result = self.output.write(text)
        self.pending += text
        while '\n' in self.pending:
            line, self.pending = self.pending.split('\n', 1)
            match = _METRIC.match(line)
            if match:
                step, loss, score = match.groups()
                values = [float(loss)] + ([float(score)] if score is not None else [])
                if not all(math.isfinite(value) for value in values):
                    continue
                self.losses.append([int(step), values[0]])
                if score is not None:
                    self.validation.append([int(step), values[1]])
            if match or line.startswith('Early stopping at step '):
                self.publish(line)
        self.pending = self.pending[-8192:]
        return result

    def publish(self, last):
        if self.disabled:
            return
        data = dict(version=1, last=last[:2000], losses=list(self.losses), validation=list(self.validation))
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', dir=self.path.parent, prefix='.progress-', delete=False) as file:
                temporary = Path(file.name)
                json.dump(data, file, allow_nan=False)
            temporary.replace(self.path)
        except OSError as error:
            self.disabled = True
            warnings.warn(f'Structured progress unavailable; using training log: {error}', stacklevel=2)
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass


def read_progress(path):
    """Reject malformed/oversized data, letting the caller fall back to logs."""
    with Path(path).open('rb') as file:
        raw = file.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError('Progress snapshot too large')
    data = json.loads(raw)
    if not isinstance(data, dict) or data.get('version') != 1 or not isinstance(data.get('last'), str) or len(data['last']) > 2000:
        raise ValueError('Invalid progress snapshot')
    for name in ('losses', 'validation'):
        rows = data.get(name)
        if not isinstance(rows, list) or len(rows) > 100:
            raise ValueError('Invalid progress metrics')
        for row in rows:
            if (not isinstance(row, list) or len(row) != 2 or type(row[0]) is not int or row[0] < 0
                    or type(row[1]) not in (int, float) or abs(row[1]) > 1e300 or not math.isfinite(row[1])):
                raise ValueError('Invalid progress metric')
    return data['last'], data['losses'], data['validation']
