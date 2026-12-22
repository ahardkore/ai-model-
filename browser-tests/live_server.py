"""Disposable real dashboard for browser integration tests; no auth bypasses."""
from pathlib import Path
import signal
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import dashboard
from assistant import Assistant
from studio import Studio


def interrupted(*args):
    raise KeyboardInterrupt


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, interrupted)
    with TemporaryDirectory(prefix='grove-browser-') as folder:
        root = Path(folder)
        dashboard.args = SimpleNamespace(preview=True)
        dashboard.preview_token = 'integration-only-password'
        dashboard.cfg = dict(models={}, profiles={'Default':''}, knowledge={},
                             packs_db=str(root/'packs.db'), studio_index=str(root/'documents.db'))
        dashboard.bot = Assistant(dashboard.cfg, str(root/'assistant.db'))
        dashboard.studio = Studio(root, dashboard.cfg, preview=True)
        dashboard.timings = []
        server = dashboard.BoundedHTTPServer(('127.0.0.1', 0), dashboard.Handler)
        print(f'READY http://127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
            dashboard.bot.release_engine()
