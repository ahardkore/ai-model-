"""One cached dashboard document; API responses remain uncached."""
import gzip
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
    def __init__(self, path, content_type="text/html; charset=utf-8"):
        self.path = Path(path)
        self.content_type = content_type
        self._lock = threading.Lock()
        self._cache = None

    def response(self, encoding='', match=''):
        with self._lock:
            stat = self.path.stat()
            signature = (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
            if self._cache is None or self._cache[0] != signature:
                data = self.path.read_bytes()
                # Weak tag: both representations have identical page semantics.
                tag = 'W/"' + '-'.join(format(n, 'x') for n in signature) + '"'
                self._cache = signature, data, gzip.compress(data, compresslevel=1, mtime=0), tag
            _, data, compressed, tag = self._cache
        headers = {'Content-Type': self.content_type,
                   'Cache-Control': 'private, no-cache', 'Vary': 'Accept-Encoding', 'ETag': tag}
        tags = [part.strip().removeprefix('W/') for part in match.split(',')]
        if '*' in tags or tag.removeprefix('W/') in tags:
            return 304, headers, b''
        if accepts_gzip(encoding):
            data = compressed
            headers['Content-Encoding'] = 'gzip'
        headers['Content-Length'] = str(len(data))
        return 200, headers, data
