"""One cached dashboard document; API responses remain uncached."""
import gzip
import hashlib
import threading
from pathlib import Path


def accepts_gzip(value):
    choices = {}
    for item in value.split(','):
        parts = item.strip().lower().split(';')
        quality = 1.0
        for parameter in parts[1:]:
            if parameter.strip().startswith('q='):
                try:
                    quality = float(parameter.strip()[2:])
                except ValueError:
                    quality = 0
        choices[parts[0].strip()] = quality if 0 <= quality <= 1 else 0
    return choices.get('gzip', choices.get('*', 0)) > 0


class StaticPage:
    def __init__(self, path, content_type="text/html; charset=utf-8", *, data=None, immutable=False):
        self.path = Path(path)
        self.data = data
        self.immutable = immutable
        self.content_type = content_type
        self._lock = threading.Lock()
        self._cache = None

    def response(self, encoding='', match=''):
        with self._lock:
            if self.data is None:
                stat = self.path.stat()
                signature = (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
            else:
                signature = (0,)
            if self._cache is None or self._cache[0] != signature:
                data = self.path.read_bytes() if self.data is None else self.data
                # Weak tag: both representations have identical page semantics.
                tag = 'W/"' + hashlib.sha256(data).hexdigest() + '"'
                self._cache = signature, data, gzip.compress(data, compresslevel=1, mtime=0), tag
            _, data, compressed, tag = self._cache
        headers = {'Content-Type': self.content_type,
                   'Cache-Control': ('private, max-age=31536000, immutable' if self.immutable else 'private, no-cache'), 'Vary': 'Accept-Encoding', 'ETag': tag}
        tags = [part.strip().removeprefix('W/') for part in match.split(',')]
        if '*' in tags or tag.removeprefix('W/') in tags:
            return 304, headers, b''
        if accepts_gzip(encoding):
            data = compressed
            headers['Content-Encoding'] = 'gzip'
        headers['Content-Length'] = str(len(data))
        return 200, headers, data
