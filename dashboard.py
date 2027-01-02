import argparse
import shutil
import base64
import binascii
import hmac
from urllib.parse import urlsplit
from deferred_module import DeferredModule
packs08 = DeferredModule("packs08")
import json
import os
from cpu_policy import configure_cpu_threads
configure_cpu_threads()  # Before assistant.py imports NumPy; applies the resource profiles.
import low_power
import pi_zero
import wake_word
import hailo_hat
import nvidia_cuda
import user_settings
import threading
import socket
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn
from pathlib import Path
from assistant import Assistant, ensure_default_profiles, history
from hardware import report
from workspace import project
def check(*args, **kwargs):
    from diagnostics import check as run_check
    return run_check(*args, **kwargs)


def rss(pid):
    from diagnostics import rss as read_rss
    return read_rss(pid)
from time import perf_counter, monotonic
from studio import Studio
from tools import due_reminders
import database
from contextlib import closing
from worker import discover
from book_jobs import BookJobs
from dashboard_assets import dashboard_page, dashboard_assets, restart_needed
import metrics_export
from dashboard_coding import CODING_ACTIONS, handle_coding
from dashboard_applications import APPLICATION_ACTIONS
from dashboard_research import RESEARCH_ACTIONS
from dashboard_system import SYSTEM_ACTIONS, handle_system
from dashboard_icm import ICM_ACTIONS, handle_icm
import system_tuning
import rea_mcp
import politeness
from push_events import Hub, RevisionWatcher, bare_host, start_events_server
from request_validation import RequestValidationError, validate_request, validate_session


book_jobs = None
evaluation_jobs = None
analysis_jobs = None
chat_jobs = None
code_workspace = None
state_lock = threading.RLock()
assistant_lock = threading.Lock()
# Opt-in wake word (settings.json wake_word). Built in the __main__ block; None until then.
wake_listener = None
WAKE_SESSION = 'wake-word'


def wake_status():
    if wake_listener is None:
        return dict(enabled=False, state=wake_word.OFF, reason=None, model=None,
                    threshold=None, triggers=0, last=None)
    return wake_listener.status()


def wake_control(on):
    """Turn the wake listener on (resume) or off (pause). The off switch releases the microphone."""
    if type(on) is not bool:
        raise ValueError('on must be true or false.')
    if wake_listener is None:
        raise ValueError('The wake word is not configured.')
    if on:
        wake_listener.resume()  # raises WakeWordError if the settings block is invalid
    else:
        wake_listener.pause()
    return wake_status()


def _with_wake_paused(action):
    """Run action with the wake listener paused, then restore it if it was listening.

    The listener must not hear the speaker or the microphone while this runs:
    speech output can be heard as the wake word, and recording holds the mic.
    """
    listener = wake_listener
    was_on = listener is not None and listener.status()['state'] in (wake_word.LISTENING, wake_word.COMMAND)
    if was_on:
        listener.pause()
    try:
        return action()
    finally:
        if was_on:
            listener.resume()


def listen_with_wake_paused(bot):
    """The microphone button. Pauses the wake listener while it records, then restores it."""
    return _with_wake_paused(bot.listen)


def speak_with_wake_paused(answer):
    """Speak a typed answer without the wake listener hearing the speaker."""
    from devices import speak
    return _with_wake_paused(lambda: speak(answer))
upload_slots = threading.BoundedSemaphore(2)


LOOPBACK_HOSTS = frozenset({'localhost:8080', '127.0.0.1:8080', '[::1]:8080'})



def resolve_data_root(cfg):
    """Where generated state lives: settings.json data_root wins, then
    GROVE_DATA_ROOT, then ./grove-data (the historical cwd-relative
    default). Configured relative values resolve beside the program, so
    a mounted storage drive is normally named by absolute path."""
    home = Path(__file__).resolve().parent
    raw = cfg.get('data_root') if isinstance(cfg, dict) else None
    if not (isinstance(raw, str) and raw.strip()):
        raw = os.environ.get('GROVE_DATA_ROOT', '')
    if isinstance(raw, str) and raw.strip():
        path = Path(os.path.expandvars(raw.strip()))
        return path if path.is_absolute() else home / path
    return Path('grove-data')


def assistant_db_path(root_dir):
    """Chat-history database location.

    New installs put it under the data root; an existing legacy
    ./assistant.db beside the program keeps winning so upgrades never
    strand history. Once the data-root file exists it takes over.
    """
    candidate = Path(root_dir) / 'assistant.db'
    if candidate.exists():
        return str(candidate)
    legacy = Path('assistant.db')
    return str(legacy) if legacy.exists() else str(candidate)

def data_file_defaults(cfg, root):
    """Point the documents/packs databases at the data folder for new installs.

    An existing knowledge.db / packs.db beside the program keeps winning
    (upgrades never move history); otherwise new databases are created
    under the data root so generated storage lives with the rest of the
    data folder. Explicit settings.json values (index / packs_db) always
    win, as do the preview-mode sentinels (index=False).
    """
    if cfg.get('index') is None:
        cfg['index'] = 'knowledge.db' if Path('knowledge.db').exists() else str(Path(root) / 'knowledge.db')
    if cfg.get('packs_db') is None:
        cfg['packs_db'] = 'packs.db' if Path('packs.db').exists() else str(Path(root) / 'packs.db')
    return cfg



def enrolled_machines(cfg):
    """Machines for the Main-machine dropdown: this dashboard + enrolled workers.

    The inventory is read (never probed) so the settings panel lists every
    registered machine even while some are offline. Any inventory problem
    (missing file, invalid entries) falls back to just this machine; the
    Workers checks surface the underlying error.
    """
    machines = [dict(id='__this__', label='This machine', host=None, this=True)]
    try:
        from cluster_client import load_inventory
        home = Path(__file__).resolve().parent
        raw = cfg.get('cluster_inventory') if isinstance(cfg, dict) else None
        path = Path(raw) if isinstance(raw, str) and raw else home / 'cluster.json'
        if not path.is_absolute():
            path = home / path
        for worker in load_inventory(path):
            machines.append(dict(id=str(worker.get('id')), label=str(worker.get('id')),
                                 host=urlsplit(str(worker.get('url', ''))).hostname, this=False))
    except Exception:
        pass
    return machines


def allowed_hosts():
    """Host headers this server accepts. Extra hosts are an explicit opt-in.

    The default keeps the loopback-only behaviour of a desktop install. A
    Pi Zero W reached over the LAN needs its own name/IP listed in
    GROVE_ALLOWED_HOSTS (the Zero W installer does this for you); there is
    deliberately no wildcard, so DNS-rebinding style Host headers stay out.
    """
    hosts = set(LOOPBACK_HOSTS)
    allowed = 'abcdefghijklmnopqrstuvwxyz0123456789.-:[]'
    for item in os.environ.get('GROVE_ALLOWED_HOSTS', '').split(','):
        item = item.strip().lower()
        if not item or any(char not in allowed for char in item):
            continue  # Wildcards, spaces and schemes are not host headers.
        if ':' not in item or (item.startswith('[') and item.endswith(']')):
            item += ':8080'  # A bare hostname or bare [IPv6] implies the default port.
        hosts.add(item)
    return hosts


def events_host_allowed(host_header):
    """Host check for the push listener: the same allowlist, port-insensitive."""
    allowed = {bare_host(item) for item in allowed_hosts()}
    return bare_host(host_header) in allowed


def http_slots():
    """Concurrent request ceiling; small boards must not fork many handlers."""
    try:
        value = int(os.environ.get('GROVE_HTTP_SLOTS', pi_zero.profile()['http_slots']))
        return value if 1 <= value <= 64 else 8
    except (TypeError, ValueError):
        return pi_zero.profile()['http_slots']


def autonomy_enabled():
    """Idle autonomy needs a spare core and the operator's permission."""
    return not pi_zero.enabled() and low_power.autonomy_allowed()


def _version():
    try:
        return Path(__file__).resolve().with_name('VERSION').read_text(encoding='utf8').strip()[:40] or None
    except OSError:
        return None


def _configured_workers():
    """Workers listed in the cluster inventory, or None when it cannot be read.

    A missing inventory is 0 workers. An unreadable or invalid one is None, so
    the scrape omits the sample rather than reporting a false zero.
    """
    from cluster_client import load_inventory
    raw = cfg.get('cluster_inventory') if isinstance(cfg, dict) else None
    path = Path(raw) if isinstance(raw, str) and raw else Path(__file__).resolve().parent / 'cluster.json'
    if not path.is_absolute():
        path = Path(__file__).resolve().parent / path
    try:
        return len(load_inventory(path))
    except FileNotFoundError:
        return 0
    except Exception:
        return None


def metrics_readings():
    """What /metrics reports for one scrape. Missing sources give None, never zero.

    Nothing here takes state_lock. A scrape must not wait behind a model
    answer, so the resident model and worker are read as plain attributes.
    """
    readings = dict(version=_version(), temperature_c=metrics_export.read_temperature(),
                    server_rss_mib=rss(os.getpid()))
    try:
        from memory_policy import host_memory
        memory = host_memory()
        readings['memory_total_mib'] = memory.get('MemTotal')
        readings['memory_available_mib'] = memory.get('MemAvailable')
    except Exception:
        pass
    try:
        readings['load_1m'] = round(os.getloadavg()[0], 2)
    except (OSError, AttributeError):
        pass
    engine = globals().get('bot')
    if engine is not None:
        readings['model_resident'] = bool(engine.loaded)
        worker = getattr(getattr(engine.engine, 'proc', None), 'pid', None)
        readings['worker_rss_mib'] = rss(worker) if worker else None
    readings['asks_total'], readings['ask_seconds_total'] = metrics_export.ASKS.snapshot()
    try:
        readings['cluster_workers_configured'] = _configured_workers()
    except Exception:
        readings['cluster_workers_configured'] = None
    return readings


def status():
    data = report()
    data['hailo_hat'] = hailo_hat.profile()
    try:
        lamq_cuda = nvidia_cuda.profile()
        if lamq_cuda.get('eligible'):
            from chat_model_setup import lamq_cuda_options
            lamq_cuda['models'] = lamq_cuda_options(lamq_cuda.get('gpus'))
        else:
            lamq_cuda['models'] = []
    except Exception:
        lamq_cuda = {'eligible': False, 'models': [], 'gpus': []}
    data['lamq_cuda'] = lamq_cuda
    try:
        data['idle_autonomy'] = dict(enabled=autonomy_enabled(),
                                     scheduler=bool(globals().get('idle_runtime_enabled')))
    except Exception:
        data['idle_autonomy'] = dict(enabled=False, scheduler=False)
    try:
        data['restart_needed'] = restart_needed()
    except Exception:
        data['restart_needed'] = False
    try:
        data['low_power'] = low_power.profile()
    except Exception:
        data['low_power'] = None
    try:
        data['zero_w'] = pi_zero.enabled()
    except Exception:
        data['zero_w'] = False
    data['system_tuning'] = system_tuning.status_summary()
    data['rea_mcp'] = rea_mcp.status()
    worker = getattr(getattr(bot.engine,'proc',None),'pid',None)
    data.update(resident=bot.loaded, worker_mib=rss(worker) if worker else None,
                server_mib=rss(os.getpid()), requests=list(timings))
    try:
        data['load'] = round(os.getloadavg()[0], 2)
    except (OSError, AttributeError):
        data['load'] = None  # Not supplied by Windows; never invent a reading.
    try:
        data['temperature'] = round(float(Path('/sys/class/thermal/thermal_zone0/temp').read_text())/1000,1)
    except (OSError, ValueError):
        data['temperature'] = None
    log = Path('training.log')
    data['training'] = 'No training log'
    if log.exists():
        with log.open('rb') as file:
            file.seek(max(0, log.stat().st_size-1024))
            lines = file.read().decode(errors='replace').splitlines()
            if lines:
                data['training'] = lines[-1] if not args.preview else 'Demo training complete'
    return data


HEADER_TIMEOUT = 15
BODY_TIMEOUT = 120  # Total body-read deadline, including a slow but active client.


class BoundedHTTPServer(ThreadingMixIn, HTTPServer):
    # Limit idle/slow connections; application state is serialized separately.
    daemon_threads = True
    # How long a new connection may wait for a free handler slot. A slow model
    # answer holds its slot for its whole duration, so a burst of status polls
    # and asset loads can briefly exhaust the budget on a small machine.
    slot_wait = 5.0
    def __init__(self, *args, **kwargs):
        self.slots = threading.BoundedSemaphore(http_slots())
        super().__init__(*args, **kwargs)

    def reject_busy(self, request):
        """Answer 503 instead of resetting the connection.

        Dropping the socket surfaced as a failed page load or a network error
        in the browser, which looks like Grove crashed. A JSON 503 with
        Retry-After is retryable and says what happened.
        """
        body = b'{"error":"Grove is busy; try again shortly","code":"busy","retry":true}'
        try:
            request.sendall(b'HTTP/1.0 503 Service Unavailable\r\n'
                            b'Content-Type: application/json\r\n'
                            b'Cache-Control: no-store\r\n'
                            b'Retry-After: 2\r\n'
                            b'Content-Length: ' + str(len(body)).encode() + b'\r\n'
                            b'Connection: close\r\n\r\n' + body)
        except OSError:
            pass  # A client that already left needs no reply.
        finally:
            self.shutdown_request(request)

    def process_request(self, request, client_address):
        try:
            acquired = self.slots.acquire(blocking=True, timeout=self.slot_wait)
        except TypeError:  # A stand-in without timeout support (tests, old runtimes).
            acquired = self.slots.acquire(blocking=False)
        if not acquired:
            self.reject_busy(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


class Handler(BaseHTTPRequestHandler):
    # Bound header and body read times for every connection.
    def setup(self):
        super().setup()
        self.connection.settimeout(10)
        def expire_headers():
            try:
                self.connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        self.header_timer = threading.Timer(HEADER_TIMEOUT, expire_headers)
        self.header_timer.daemon = True
        self.header_timer.start()

    def handle_one_request(self):
        try:
            super().handle_one_request()
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def parse_request(self):
        try:
            return super().parse_request()
        finally:
            self.header_timer.cancel()

    def finish(self):
        self.header_timer.cancel()
        super().finish()

    def read_body(self, size, stream):
        deadline = monotonic() + BODY_TIMEOUT
        try:
            while size:
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise TimeoutError('Request body timed out')
                self.connection.settimeout(min(10, remaining))
                data = self.rfile.read1(min(size, 65536))
                if not data:
                    raise ValueError('Incomplete request body')
                stream.write(data)
                size -= len(data)
        finally:
            self.connection.settimeout(10)

    def authorized(self):
        hosts = self.headers.get_all('Host') or []
        if len(hosts) > 1:
            # RFC 7230 5.4: a request with more than one Host is malformed, and
            # a proxy that picks a different one than we do is a request split.
            self.send_error(400, 'Duplicate Host header')
            return False
        host = (hosts[0] if hosts else '').strip().lower()
        if not args.preview and host not in allowed_hosts():
            self.send_error(403, 'Invalid host')
            return False
        origin = self.headers.get('Origin')
        if origin:
            parsed = urlsplit(origin)
            if parsed.scheme not in ('http', 'https') or parsed.netloc != host:
                self.send_error(403, 'Invalid origin')
                return False
        if args.preview:
            try:
                scheme, encoded = self.headers.get('Authorization', '').split(' ', 1)
                credentials = base64.b64decode(encoded, validate=True).decode('utf-8')
                valid = scheme.lower() == 'basic' and hmac.compare_digest(credentials.encode('utf-8'), ('grove:' + preview_token).encode('utf-8'))
            except (ValueError, UnicodeError, binascii.Error):
                valid = False
            if not valid:
                self.send_response(401)
                self.send_header('WWW-Authenticate', 'Basic realm="Grove preview"')
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                return False
        return True

    def reply(self, obj, code=200):
        html = isinstance(obj, bytes)
        try:
            self.send_response(code)
            self.send_header('Content-Type', 'text/html; charset=utf-8' if html else 'application/json')
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(obj if html else json.dumps(obj).encode())
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            # The browser gave up while a slow model was answering; the request
            # is already logged, and a half-written reply cannot be repaired.
            self.close_connection = True

    def do_GET(self):
        if not self.authorized():
            return
        self.get_authorized()

    def get_authorized(self):
        if self.path == '/' or self.path in dashboard_assets:
            page = dashboard_page if self.path == '/' else dashboard_assets[self.path]
            code, headers, body = page.response(
                self.headers.get('Accept-Encoding', ''), self.headers.get('If-None-Match', ''))
            self.send_response(code)
            self.send_header('X-Content-Type-Options', 'nosniff')
            for name, value in headers.items():
                self.send_header(name, value)
            self.end_headers()
            if body:
                self.wfile.write(body)
            return
        if self.path.startswith(('/export/', '/native/')):
            name = self.path[8:]
            native = self.path.startswith('/native/')
            with state_lock:
                available = name in studio.status()['versions']
            if not available:
                return self.send_error(404)
            import shutil
            import tempfile
            path = studio.root/(name+'.npz')
            extension = 'grove' if native else 'npz'
            with tempfile.TemporaryFile() if native else path.open('rb') as file:
                if native:
                    from native_export import export_limited
                    try:
                        export_limited(path, file)
                    except ValueError as error:
                        return self.reply(dict(error=str(error)), 503)
                self.send_response(200)
                self.send_header('Content-Type','application/octet-stream')
                self.send_header('Content-Disposition', f'attachment; filename={name}.{extension}')
                self.end_headers()
                shutil.copyfileobj(file, self.wfile)
            return
        parsed = urlsplit(self.path)
        if parsed.path == '/cluster/worker-setup.sh':
            if args.preview:
                return self.reply(dict(error='Worker setup is unavailable in shared preview'),403)
            from urllib.parse import parse_qs
            from cluster_setup import guided_installer, identifier
            query = parse_qs(parsed.query, keep_blank_values=True)
            allowed = ('id','host','port','backend','model','test_image','start')
            unknown = sorted(set(query) - set(allowed))
            if unknown:
                return self.reply(dict(error='Unknown worker setup option: ' + unknown[0]),400)
            options = {key: values[0] for key, values in query.items()}
            if 'port' in options:
                try:
                    options['port'] = int(options['port'])
                except ValueError:
                    return self.reply(dict(error='Use a port from 1 to 65535'),400)
            if 'start' in options:
                if options['start'] not in ('0','1'):
                    return self.reply(dict(error='Invalid service start option'),400)
                options['start'] = options['start'] == '1'
            try:
                raw = guided_installer(options)
                worker_id = identifier(options.get('id',''))
            except ValueError as error:
                return self.reply(dict(error=str(error)),400)
            except OSError as error:
                # A missing payload file used to kill the handler thread and
                # drop the connection, which browsers report only as a
                # connection failure. Say what is actually missing instead.
                detail = str(getattr(error, 'filename', '') or error)[:120]
                return self.reply(dict(error='Worker setup file could not be built (' + detail
                    + '). The Grove folder is incomplete; update or reinstall Grove, then restart the dashboard.'),500)
            self.send_response(200)
            self.send_header('Content-Type','application/x-shellscript')
            self.send_header('Content-Disposition','attachment; filename="grove-worker-'+worker_id+'.sh"')
            self.send_header('Cache-Control','no-store')
            self.send_header('Content-Length',str(len(raw)))
            self.end_headers();self.wfile.write(raw)
            return
        if self.path == '/cluster/worker.zip':
            if args.preview:
                return self.reply(dict(error='Cluster setup is unavailable in shared preview'),403)
            from io import BytesIO
            import zipfile
            from cluster_setup import WORKER_FILES, HERE
            try:
                stream=BytesIO()
                with zipfile.ZipFile(stream,'w',zipfile.ZIP_DEFLATED) as archive:
                    for name in WORKER_FILES:
                        archive.write(HERE/name,name)
                    archive.writestr('START-HERE.txt','Unpack into a permanent folder on your chosen Pi. Run: python3 cluster_setup.py\nThe guided setup needs Python 3.10+, OpenSSL, and a systemd user manager. Docker/test images and Ollama/models must already be provisioned for those capabilities. No automatic downloads.\n')
                raw=stream.getvalue()
            except OSError as error:
                # Same dropped-connection failure as the guided setup route:
                # report the missing file instead of dying mid-request.
                detail = str(getattr(error, 'filename', '') or error)[:120]
                return self.reply(dict(error='Worker package could not be built (' + detail
                    + '). The Grove folder is incomplete; update or reinstall Grove, then restart the dashboard.'),500)
            self.send_response(200)
            self.send_header('Content-Type','application/zip')
            self.send_header('Content-Disposition','attachment; filename="grove-worker.zip"')
            self.send_header('Cache-Control','no-store')
            self.send_header('Content-Length',str(len(raw)))
            self.end_headers();self.wfile.write(raw)
            return
        if parsed.path == '/backup/download':
            if args.preview:
                return self.reply(dict(error='Backup download is unavailable in shared preview'),403)
            from urllib.parse import parse_qs
            import shutil as _shutil
            query = parse_qs(parsed.query, keep_blank_values=True)
            name = Path(query.get('file', [''])[0]).name
            backups = (studio.root/'backups').resolve()
            target = (backups/name).resolve()
            if not name.startswith('grove-backup-') or not name.endswith('.zip') or backups not in target.parents or not target.is_file():
                return self.reply(dict(error='No such backup file. Create a backup first.'),404)
            size = target.stat().st_size
            self.send_response(200)
            self.send_header('Content-Type','application/zip')
            self.send_header('Content-Disposition','attachment; filename="' + name + '"')
            self.send_header('Cache-Control','no-store')
            self.send_header('Content-Length',str(size))
            self.end_headers()
            with target.open('rb') as stream:
                _shutil.copyfileobj(stream, self.wfile, 65536)
            return
        if self.path == '/autonomy/settings':
            if args.preview:
                return self.reply(dict(disabled=True,message='Idle autonomy settings are local-only'))
            from autonomy_settings import load
            from improvement_planner import task_id
            from autonomy_briefing import briefing, scheduler_status
            try:
                plan=json.loads((Path(__file__).resolve().parent/'improvement.json').read_text())
                return self.reply(dict(settings=load(studio.root,plan),
                                  briefing=briefing(studio.root/'improvement'),
                                  scheduler=scheduler_status(studio.root/'improvement'),
                                  tasks=[dict(id=task_id(task),label=', '.join(task['targets'])) for task in plan['tasks']]))
            except (OSError,ValueError,KeyError,TypeError) as error:
                return self.reply(dict(error='Autonomy settings unavailable: '+str(error)),400)
        if self.path == '/user-settings':
            if args.preview:
                return self.reply(dict(disabled=True,message='JSON settings are local-only'))
            try:
                return self.reply(dict(files=user_settings.load_all(Path(__file__).resolve().parent),
                                          machines=enrolled_machines(cfg)))
            except (OSError,ValueError) as error:
                return self.reply(dict(error='JSON settings unavailable: '+str(error)),400)
        if self.path == '/chat-routing':
            from chat_routing import defaults, snapshot
            if args.preview:
                return self.reply(dict(disabled=True,settings=defaults(),models=[],available=False,
                                       message='Auto model selection is local-only in shared preview.'))
            try:
                return self.reply(snapshot(studio.root, cfg.get('models', {})))
            except (OSError, ValueError) as error:
                return self.reply(dict(error='Auto chat settings unavailable: '+str(error)),400)
        if self.path == '/activity':
            from activity_view import snapshot
            return self.reply(snapshot(studio.root, args.preview))
        if self.path == '/packs':
            return self.reply(packs08.inventory(bot.packs))
        if self.path == '/stem':
            from science07 import FORMULAS,BIO
            from electronics_catalog import CATALOG
            from subject_tools import CATALOG as SUBJECTS
            return self.reply(dict(formulas={name:dict(inputs=spec,unit=unit,rule=rule)
                                   for name,(spec,unit,rule,_) in FORMULAS.items()},biology=list(BIO),electronics=CATALOG,subjects=SUBJECTS))
        if self.path == '/diagnostics':
            return self.reply(check(cfg,args.preview))
        if self.path in ('/status', '/status?details=0'):
            with state_lock:
                if not args.preview:
                    from chat_model_setup import register
                    register(cfg, studio.root)
                state = studio.status(details=False) if self.path.endswith("?details=0") else studio.status()
                auto_chat = False
                if not args.preview:
                    from chat_routing import load
                    try:
                        auto_chat = load(studio.root)['enabled']
                    except (OSError, ValueError):
                        pass  # The dedicated settings endpoint reports the precise error.
                payload = dict(**status(), studio=state, wake=wake_status(), models=['Local tools','Auto',*(name for name in cfg['models'] if name not in ('Auto','Local tools'))],
                               profiles=list(cfg['profiles']), auto_chat=auto_chat,
                               mic=bool(cfg.get('vosk')), camera=bool(cfg.get('camera')), speaker=cfg.get('speaker'), fetch=politeness.snapshot())
            try:
                import inbox as _inbox
                payload['inbox_unread'] = _inbox.unread_count(studio.root)
            except Exception:
                payload['inbox_unread'] = 0
            return self.reply(payload)
        if self.path == '/metrics':
            return self.metrics_reply()
        self.send_error(404)

    def metrics_reply(self):
        # Read-only text for a Prometheus scraper. It sits behind authorized(),
        # like every other GET route, and it is GET-only (do_POST refuses it).
        try:
            body = metrics_export.render(metrics_export.snapshot(metrics_readings())).encode('utf-8')
        except ValueError:
            return self.send_error(500)
        try:
            self.send_response(200)
            self.send_header('Content-Type', metrics_export.CONTENT_TYPE)
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            self.close_connection = True

    def _worker_relay(self):
        # Machine-to-machine fallback: a model-less worker dashboard (for
        # example a Pi Zero W) forwards plain questions to this coordinator.
        # Browser protections in authorized() do not apply to a token
        # client; the registered worker token validated by handle_relay is
        # the credential. Slash commands are refused there.
        hosts = self.headers.get_all('Host') or []
        if len(hosts) > 1:
            return self.send_error(400, 'Duplicate Host header')
        if self.headers.get('Content-Length') is None:
            return self.reply(dict(error='Missing Content-Length'), 400)
        try:
            size = int(self.headers['Content-Length'])
        except ValueError:
            return self.reply(dict(error='Content-Length must be a whole number of bytes'), 400)
        if size <= 0 or size > 32768:
            return self.reply(dict(error='Invalid relay request size'), 400)
        body = self.rfile.read(size)
        from coordinator_relay import handle_relay
        inventory = None
        cfg = globals().get('cfg') or {}
        raw = cfg.get('cluster_inventory') if isinstance(cfg, dict) else None
        if isinstance(raw, str) and raw:
            inventory = Path(raw)
            if not inventory.is_absolute():
                inventory = Path(__file__).resolve().parent / inventory
        def answer(text, worker_id):
            return bot.ask(text, 'worker-relay:' + worker_id, 'Auto', 'Default')
        status, payload = handle_relay(body, self.headers.get('Authorization'), answer, inventory_path=inventory)
        return self.reply(payload, status)

    def do_POST(self):
        if self.path == '/worker-relay':
            return self._worker_relay()
        if not self.authorized():
            return
        if self.path not in ('/api','/book','/prepare-training','/backup/upload') or self.headers.get('X-Pi') != '1':
            return self.send_error(403)
        try:
            # Missing headers come back as None from email.message, so name the
            # real problem instead of letting int()/unquote() raise inside.
            if self.headers.get('Content-Length') is None:
                raise ValueError('Missing Content-Length header (chunked uploads are not supported)')
            try:
                size = int(self.headers['Content-Length'])
            except ValueError:
                raise ValueError('Content-Length must be a whole number of bytes') from None
            if size <= 0:
                raise ValueError('Content-Length must be greater than zero')
            if self.path in ('/book','/prepare-training'):
                preparing = self.path == '/prepare-training'
                if preparing and args.preview:
                    raise ValueError('Training document preparation is disabled in shared preview')
                from tempfile import TemporaryDirectory
                from urllib.parse import unquote
                if not 0<size<=(4 if args.preview else 256)*1024*1024:
                    raise ValueError('Book size limit: 4 MiB preview, 256 MiB local dashboard. Use books.py for larger files.')
                session=validate_session(unquote(self.headers.get('X-Session') or ''))
                if not self.headers.get('X-Book'):
                    raise ValueError('Missing X-Book header: name the file being uploaded')
                name=Path(unquote(self.headers['X-Book'])).name
                if not name or name in ('.', '..'):
                    raise ValueError('X-Book must be a file name')
                from session_state import current
                accepted_generation = current(bot.db, session)
                if not upload_slots.acquire(blocking=False):
                    return self.reply(dict(error='Too many concurrent uploads'), 503)
                try:
                    folder = TemporaryDirectory()
                    try:
                        with (Path(folder.name)/'upload').open('wb') as stream:
                            self.read_body(size, stream)
                        if preparing:
                            options = {key:self.headers.get(header) == '1' for key,header in
                                       [('layout','X-Layout'),('ocr','X-OCR'),('rejoin','X-Rejoin')]}
                            if options['ocr'] and pi_zero.enabled():
                                raise ValueError('OCR is not available on the Pi Zero W profile '
                                                 '(no OpenCV/RapidOCR). Import text, EPUB or text-based PDF files instead.')
                            options['remove_headers'] = self.headers.get('X-Keep-Headers') != '1'
                            token = analysis_jobs.start_preparation(session, folder, name, options)
                        else:
                            token = book_jobs.start(bot.db, session, folder, name, args.preview, expected_generation=accepted_generation)
                    except Exception:
                        folder.cleanup()
                        raise
                finally:
                    upload_slots.release()
                return self.reply(dict(job=token), 202)
            if self.path == '/backup/upload':
                if args.preview:
                    raise ValueError('Backup restore is unavailable in shared preview')
                if not 0 < size <= 256*1024*1024:
                    raise ValueError('Backup bundle size limit: 256 MiB. Use grove_handover.py for larger bundles.')
                from urllib.parse import unquote as _unquote
                session = validate_session(_unquote(self.headers.get('X-Session') or ''))
                from session_state import current
                current(bot.db, session)
                if not upload_slots.acquire(blocking=False):
                    return self.reply(dict(error='Too many concurrent uploads'), 503)
                try:
                    import grove_handover
                    from datetime import datetime as _dt, timezone as _tz
                    backups = studio.root/'backups'
                    backups.mkdir(mode=0o700, parents=True, exist_ok=True)
                    stamp = _dt.now(_tz.utc).strftime('%Y%m%dT%H%M%SZ')
                    upload = backups/('upload-' + stamp + '.zip')
                    with upload.open('wb') as stream:
                        self.read_body(size, stream)
                    staging_name = 'restored-' + stamp
                    staging = backups/staging_name
                    try:
                        grove_handover.extract_bundle_zip(upload, staging)
                        check = grove_handover.verify_bundle(staging)
                    except grove_handover.HandoverError as error:
                        shutil.rmtree(staging, ignore_errors=True)
                        upload.unlink(missing_ok=True)
                        return self.reply(dict(error=str(error)), 400)
                    if not check['ok']:
                        shutil.rmtree(staging, ignore_errors=True)
                        upload.unlink(missing_ok=True)
                        problems = '; '.join(check['problems'][:3])
                        return self.reply(dict(error='Backup failed verification: ' + problems), 400)
                    upload.unlink(missing_ok=True)
                    return self.reply(dict(staging=staging_name, verified=True,
                                           files=len(check['manifest'].get('data_files') or {}),
                                           exported_at=check['manifest'].get('exported_at')))
                finally:
                    upload_slots.release()
            limit = 8192 if args.preview else 16777216
            if size > limit:
                raise ValueError(f'Request too large (limit {limit} bytes)')
            from io import BytesIO
            body = BytesIO()
            self.read_body(size, body)
            try:
                payload = json.loads(body.getvalue())
            except (json.JSONDecodeError, UnicodeDecodeError) as error:
                raise RequestValidationError('request', 'Expected valid JSON.') from error
            req = validate_request(payload, globals().get("cfg"))
            action = req.get('action')
            unavailable = pi_zero.blocked_action(action)
            if unavailable:
                # Answer with a reason instead of importing NumPy/Chromium/
                # Ollama, which are not installed (or do not fit) on a Zero W.
                return self.reply(dict(error=unavailable), 501)
            if globals().get('idle_runtime_enabled') and action not in ('history','historyPage','due','bookJob','analysisJob','evaluationJob','chatModelJob','chatRoutingProgress'):
                from idle_autonomy import note_activity
                note_activity(studio.root)
            if action in ('analysisJob', 'cancelAnalysisJob', 'evaluationJob', 'cancelEvaluationJob',
                          'bookJob', 'cancelBookJob', 'chatModelJob', 'cancelChatModelJob', 'due', 'wakeWord',
                          'pauseAutonomy', 'resumeAutonomy', 'directAutonomy', 'checkWorkers', 'scanWorkers', 'userActivity', 'saveAutonomySettings', 'saveUserSettings',
                          'saveChatRouting', 'chatRoutingProgress','skillInfo','skillReview','markInboxRead', *ICM_ACTIONS,'createBackup','restoreBackup','addSelfCommitment','consolidateSelf','applySelfRepair','goalDisposition','setSubconsciousModel'):
                self.dispatch(req)
            elif action in ('evaluate', 'compare', 'embedLibrary', 'index', 'train', 'stop', 'resume', 'profile'):
                with state_lock:
                    self.dispatch(req)
            else:
                # The resident model and session mutations are not reentrant.
                # Reject excess requests rather than exhausting server threads.
                if not assistant_lock.acquire(blocking=False):
                    return self.reply(dict(error='Assistant is busy; try again shortly'), 503)
                try:
                    self.dispatch(req)
                finally:
                    try:
                        if action in ('ask','listen','writePassage','codeDraft','codeDraftBatch','codeImprove','codeExplain','appGenerate','appRepair','appPlan','appChange','appReview','researchAssess','researchTask','appResearchBuild','skillSuggest'):
                            touch = getattr(bot, 'touch_engine', None)
                            if touch:
                                touch()
                    finally:
                        assistant_lock.release()
        except RequestValidationError as error:
            self.reply(dict(error=str(error), code='invalid_request', field=error.field), 400)
        except database.DatabaseBusy as error:
            self.reply(dict(error=str(error)), 503)
        except Exception as error:
            routing = getattr(globals().get('bot'), 'chat_routing', None) if locals().get('action') in ('ask','listen') and locals().get('req',{}).get('model') == 'Auto' else None
            extra = {'routing':routing} if isinstance(routing, dict) else {}
            self.reply(dict(error=str(error), **extra), 400)

    def dispatch(self, req):
        action, session = req['action'], req['session']
        if action == 'wakeWord':
            return self.reply(dict(wake=wake_control(req['on'])))
        if action in ('skillInfo','skillReview','skillSuggest'):
            from dashboard_skills import handle_skills
            return self.reply(handle_skills(req,studio.root/'improvement',bot,args.preview))
        if action in SYSTEM_ACTIONS:
            return self.reply(handle_system(req,Path('.'),bot,args.preview))
        if action in ICM_ACTIONS:
            return self.reply(handle_icm(req, cfg, session, args.preview,
                                        getattr(bot, 'db', None)))
        if action in ('pauseAutonomy', 'resumeAutonomy', 'directAutonomy'):
            if args.preview:
                raise ValueError('Autonomy controls are unavailable in shared preview')
            from autonomy_control import update_control
            result = update_control(studio.root/'improvement',
                       paused=True if action == 'pauseAutonomy' else False if action == 'resumeAutonomy' else None,
                       instruction=req.get('instruction') if action == 'directAutonomy' else None)
            return self.reply(dict(owner_control=result))
        if action == 'chatRoutingProgress':
            progress = getattr(bot, 'routing_progress', None)
            return self.reply(dict(routing=progress(session, req.get('routing_id')) if progress else None))
        if action == 'saveChatRouting':
            if args.preview:
                raise ValueError('Auto model selection is unavailable in shared preview.')
            from chat_routing import RoutingConflict, save
            try:
                return self.reply(dict(settings=save(studio.root, req['settings'], cfg.get('models', {}))))
            except RoutingConflict as error:
                return self.reply(dict(error=str(error), conflict=True), 409)
        if action == 'userActivity':
            return self.reply(dict(recorded=True))
        if action == 'markInboxRead':
            if args.preview:
                raise ValueError('Inbox is unavailable in shared preview')
            import inbox
            ids = req.get('ids')
            if ids is not None and not (isinstance(ids, list) and len(ids) <= 50 and all(isinstance(x, str) for x in ids)):
                raise ValueError('Invalid inbox item selection.')
            return self.reply(dict(unread=inbox.mark_read(studio.root, ids)))
        if action == 'createBackup':
            if args.preview:
                raise ValueError('Backup is unavailable in shared preview')
            import grove_handover
            program_dir = Path(__file__).resolve().parent
            try:
                zip_path, manifest = grove_handover.create_backup_zip(program_dir, studio.root, studio.root/'backups')
            except grove_handover.HandoverError as error:
                raise ValueError(str(error)) from error
            import inbox
            inbox.post(studio.root, 'backup', 'Backup created',
                       '%s: %d data files (%d bytes), %d weights excluded.' % (zip_path.name, len(manifest['data_files']), manifest['data_bytes'], manifest.get('excluded_weights', 0)),
                       key='backup-' + zip_path.stem)
            return self.reply(dict(file=zip_path.name, files=len(manifest['data_files']),
                                   data_bytes=manifest['data_bytes'], excluded_weights=manifest.get('excluded_weights', 0),
                                   skipped_files=manifest['skipped_files'],
                                   redacted_environment=manifest['redacted_environment']))
        if action == 'restoreBackup':
            if args.preview:
                raise ValueError('Backup restore is unavailable in shared preview')
            if req.get('confirm') is not True:
                raise ValueError('Restore requires confirmation.')
            import grove_handover
            staging_name = Path(str(req.get('staging') or '')).name
            backups = studio.root/'backups'
            staging = backups/staging_name
            if not staging_name.startswith('restored-') or not staging.is_dir():
                raise ValueError('Choose a verified backup first (upload a bundle file).')
            program_dir = Path(__file__).resolve().parent
            check = grove_handover.verify_bundle(staging)
            if not check['ok']:
                raise ValueError('Bundle failed verification: ' + '; '.join(check['problems'][:3]))
            safety, _manifest = grove_handover.create_backup_zip(program_dir, studio.root, backups)
            result = grove_handover.restore_bundle(staging, program_dir, studio.root, force=True)
            import inbox
            inbox.post(studio.root, 'backup', 'Backup restored',
                       'Restored %d data files from %s. Safety backup: %s. Restart the dashboard now.' % (result['restored_data_files'], staging_name, safety.name),
                       key='restore-' + staging_name)
            return self.reply(dict(restored_data_files=result['restored_data_files'],
                                   config_backups=result['config_backups'],
                                   redacted_environment=result['redacted_environment'],
                                   safety_backup=safety.name,
                                   warning='Restart the dashboard now so restored settings and data take effect.'))
        if action in ('addSelfCommitment', 'consolidateSelf', 'applySelfRepair', 'goalDisposition', 'setSubconsciousModel'):
            if args.preview:
                raise ValueError('Self-state is unavailable in shared preview')
            import self_state
            if not self_state.enabled():
                raise ValueError('Self-state is disabled (GROVE_SELF_STATE=off)')
        if action == 'addSelfCommitment':
            text = req.get('text')
            if not isinstance(text, str) or not text.strip() or len(text) > 200:
                raise ValueError('Commitment text (up to 200 characters) is required.')
            item = self_state.add_commitment(studio.root, text)
            if item is None:
                raise ValueError('Could not record the commitment.')
            return self.reply(dict(commitment=item))
        if action == 'consolidateSelf':
            from consolidation import maintain_now
            result = maintain_now(studio.root)
            return self.reply(dict(result=result, self_state=self_state.public(studio.root)))
        if action == 'applySelfRepair':
            fix_id = req.get('id')
            if not isinstance(fix_id, str) or not fix_id or len(fix_id) > 80:
                raise ValueError('Choose a self-repair proposal.')
            import self_repair
            return self.reply(dict(result=self_repair.apply_fix(studio.root, fix_id)))
        if action == 'goalDisposition':
            gid = req.get('id')
            disposition = req.get('disposition')
            if not isinstance(gid, str) or not gid or len(gid) > 80:
                raise ValueError('Choose a goal.')
            if disposition not in ('done', 'deferred', 'dismissed'):
                raise ValueError('Disposition must be done, deferred, or dismissed.')
            import intrinsic_goals
            return self.reply(dict(goal=intrinsic_goals.disposition(studio.root, gid, disposition)))
        if action == 'setSubconsciousModel':
            model = req.get('model')
            if not isinstance(model, str) or len(model) > 200:
                raise ValueError('Choose a background summarizer model.')
            import subconscious
            return self.reply(dict(result=subconscious.set_model(studio.root, model)))
        if action == 'saveUserSettings':
            if args.preview:
                raise ValueError('JSON settings are unavailable in shared preview')
            root = Path(__file__).resolve().parent
            payload = req.get('settings') if isinstance(req.get('settings'), dict) else {}
            # Validate the App-settings environment before anything is
            # written, so a bad value can never be saved and then fail
            # to apply.
            _files = payload.get('files') if isinstance(payload.get('files'), dict) else {}
            _entry = _files.get('settings') if isinstance(_files.get('settings'), dict) else {}
            _data = _entry.get('data') if isinstance(_entry.get('data'), dict) else {}
            if 'environment' in _data:
                try:
                    user_settings.validate_environment(_data['environment'])
                except ValueError as error:
                    return self.reply(dict(error=str(error)), 400)
            try:
                before = user_settings.load_all(root)
                saved = user_settings.save_all(root, payload.get('files'))
            except user_settings.SettingsConflict as error:
                return self.reply(dict(error=str(error), conflict=True), 409)
            # Apply settings.json to the running config (the same dict the
            # assistant holds) so web access, models and hardware switches
            # take effect without a restart; keys the dashboard itself
            # injected at startup are left alone. The voice service reads
            # its file at startup, and improvement.json is re-read by the
            # idle loop, so neither needs this.
            new_settings = saved['settings']['data']
            for key in before['settings']['data']:
                if key not in new_settings and key not in ('studio_index', 'chat_routing_root', 'chat_runtime_root'):
                    cfg.pop(key, None)
            cfg.update(new_settings)
            # Apply App settings to the running process as well: saved
            # values win over the launch environment, removed keys fall
            # back to it. Restart-marked settings still only bind at the
            # next start (which re-applies this same section).
            applied_env, env_error = user_settings.apply_environment(new_settings.get('environment'))
            if env_error:
                return self.reply(dict(error='Settings saved, but App settings were not applied: ' + env_error, files=saved), 400)
            if hasattr(bot, 'commands'):
                bot.commands = saved['commands']['data']
            return self.reply(dict(files=saved, environment=applied_env))
        if action == 'saveAutonomySettings':
            if args.preview:
                raise ValueError('Idle goals are unavailable in shared preview')
            from autonomy_settings import save,SettingsConflict
            plan=json.loads((Path(__file__).resolve().parent/'improvement.json').read_text())
            try:
                return self.reply(dict(settings=save(studio.root,req.get('settings'),plan)))
            except SettingsConflict as error:
                return self.reply(dict(error=str(error),conflict=True),409)
        if action in ('checkWorkers','scanWorkers'):
            if args.preview:
                raise ValueError('Network checks are unavailable in shared preview')
            from network_workers import check, scan
            result = (check(Path(__file__).resolve().parent) if action == 'checkWorkers' else
                      scan(req.get('cidr'),req.get('port',8091)))
            return self.reply(result)
        if action == 'enrollWorker':
            if args.preview:
                raise ValueError('Worker enrollment is unavailable in shared preview')
            from cluster_onboarding import enroll
            try:
                result=enroll(req, Path(__file__).resolve().parent, Path.home())
            except Exception:
                raise ValueError('Enrollment could not complete. Check the private join file, existing identity and local permissions. Partial enrollment may be retained; reimporting the same identity is safe.') from None
            return self.reply(result)
        if action == 'historyPage':
            from memory import history_page
            return self.reply(history_page(bot.db, session, req.get('before')))
        if action == 'releaseModel':
            if args.preview:
                raise ValueError('Model release is disabled in shared preview')
            bot.release_engine()
            from devices import release_speech_model
            release_speech_model()
            unloaded=[]
            try:
                import ollama88
                for location in dict.fromkeys(bot.cfg.get('models', {}).values()):
                    if isinstance(location, str) and location.startswith('ollama:'):
                        if ollama88.unload(location[7:]):
                            unloaded.append(location[7:])
            except Exception:
                pass  # The unload pass must never fail the release itself.
            message='Local inference and cached speech models released.'
            if unloaded:
                message+=f' Unloaded Ollama model(s) gracefully: {", ".join(unloaded)}.'
            configured = getattr(bot, 'cfg', None)
            locations = configured.get('models', {}).values() if isinstance(configured, dict) else ()
            if any(isinstance(location, str) and location.startswith('lamq:')
                   for location in locations):
                # lamq serve owns its model process; there is no per-model
                # unload call, so say so instead of implying RAM was freed.
                message+=' LAMQ servers are separate processes and keep their model loaded; stop lamq serve there to free that memory.'
            message+=' No model files or conversations were deleted.'
            return self.reply(dict(message=message))
        # A finished setup can outlive its initiating tab. Restart Grove's
        # runtime on demand if the setup worker or prior dashboard stopped it.
        local_lookup = action == 'ask' and isinstance(req.get('text'), str) and req['text'].strip().partition(' ')[0] in ('/online', '/online-read', '/reason', '/coach', '/research')
        if local_lookup and req['text'].strip().startswith('/research '):
            try:
                local_lookup = json.loads(req['text'].strip().partition(' ')[2]).get('action') not in ('assess','task')
            except (ValueError,AttributeError):
                pass
        if local_lookup and req['text'].strip().startswith('/coach verify '):
            try:
                local_lookup = not json.loads(req['text'].strip()[14:]).get('model_check', False)
            except (ValueError, AttributeError):
                pass
        if action == 'ask' and not local_lookup:
            from reasoning_tools import tool_route
            local_lookup = tool_route(req['text']) is not None
        if not args.preview and not local_lookup and action in ('ask', 'writePassage', 'codeDraft', 'codeDraftBatch', 'codeImprove', 'codeExplain', 'appGenerate', 'appRepair', 'appPlan', 'appChange', 'appReview', 'researchAssess', 'researchTask', 'appResearchBuild', 'skillSuggest'):
            import chat_model_setup
            model = req.get('model')
            if isinstance(model, str) and model != 'Auto' and chat_model_setup.managed(model, globals().get('cfg', {}).get('models', {}).get(model)):
                import grove_ollama
                grove_ollama.ensure(studio.root)
        if action == 'setupLamqModel':
            if args.preview:
                raise ValueError('Model setup is disabled in shared preview.')
            # The page only shows the option on an eligible host, but the
            # check is repeated here: registration never trusts the client.
            gpu_profile = nvidia_cuda.profile()
            if not gpu_profile.get('eligible'):
                raise ValueError(gpu_profile.get('reason') or 'No eligible NVIDIA GPU detected; LAMQ models were not registered.')
            from chat_model_setup import register, setup_lamq_model
            result = setup_lamq_model(studio.root, req.get('lamq_model'), gpu_profile.get('gpus'))
            register(cfg, studio.root)
            try:
                import lamq88
                serving = lamq88.models()
            except Exception:
                serving = []
            if result['served'] in serving:
                message = result['name'] + ' registered, and lamq serve is already serving it. Choose it as the chat model.'
            else:
                message = (result['name'] + ' registered. Grove does not download LAMQ weights; '
                           'install once with: pip install \'lookatmyquant[cuda]\', then start: '
                           + result['command'] + ' — and choose the model in the chat model list.')
            reply = dict(message=message, model_name=result['name'], served=result['served'])
            if result.get('benchmark_tok_s') is not None:
                reply['benchmark_tok_s'] = result['benchmark_tok_s']
            return self.reply(reply)
        if action in ('setupChatModel', 'chatModelJob', 'cancelChatModelJob'):
            if args.preview:
                raise ValueError('Model setup is disabled in shared preview.')
            if action == 'setupChatModel':
                from chat_model_setup import MODELS
                from tempfile import TemporaryDirectory
                model = req.get('model_size')
                if not isinstance(model, str) or model not in MODELS:
                    raise ValueError('Choose a supported model.')
                return self.reply({'job': chat_jobs.start_chat_model(session, TemporaryDirectory(), studio.root, model)})
            result = chat_jobs.get(req.get('job'), session, cancel=action == 'cancelChatModelJob')
            if result.get('state') == 'done' and not result.get('error'):
                import grove_ollama
                import chat_model_setup
                try:
                    grove_ollama.ensure(studio.root)
                except Exception as error:
                    return self.reply({'state':'done', 'error':'Model downloaded, but Grove could not start its runtime: ' + str(error)})
                chat_model_setup.register(cfg, studio.root)
            return self.reply(result)
        if action == 'writePassage':
            if args.preview:
                raise ValueError('Long-form writing is disabled in shared preview.')
            return self.reply(dict(passage=bot.draft_writing(req.get('model'), req.get('instruction'), req.get('notes'), req.get('excerpt'))))
        if action in RESEARCH_ACTIONS:
            from dashboard_research import handle
            return self.reply(handle(req,root=studio.root,bot=bot,preview=args.preview))
        if action in APPLICATION_ACTIONS:
            from dashboard_applications import handle
            return self.reply(handle(req,root=studio.root,bot=bot,preview=args.preview))
        if action in CODING_ACTIONS:
            return self.reply(handle_coding(req, code_workspace=code_workspace, bot=bot, preview=args.preview))
        if action in ('analysisJob','cancelAnalysisJob'):
            return self.reply(analysis_jobs.get(req['job'], session, cancel=action == 'cancelAnalysisJob'))
        if action in ('evaluationJob','cancelEvaluationJob'):
            result=evaluation_jobs.get(req['job'], session, cancel=action == 'cancelEvaluationJob')
            if action=='evaluationJob' and not args.preview and result.get('state')=='done':
                from autonomy_store import Store
                Store(studio.root/'improvement').intake_evaluation(result.get('report',{}),req['job'],failed=bool(result.get('error')))
            return self.reply(result)
        if action in ('bookJob','cancelBookJob'):
            return self.reply(book_jobs.get(req['job'], session, cancel=action == 'cancelBookJob'))
        if action in ('project','saveEntry','removeEntry','addTask','toggleTask','removeTurn','backup','restore'):
            return self.reply(project(bot.db, session, req))
        if action in ('installPack','removePack','installAllPacks'):
            with packs08.connect(bot.packs) as db:
                if action=='installAllPacks':
                    summary=packs08.install_all(db)
                    return self.reply(dict(packs=packs08.inventory(bot.packs), **summary))
                name=req['slug']
                if name not in packs08.CATALOG:
                    raise ValueError('Manage custom packs with packs08.py')
                if action=='installPack': packs08.install(db,name)
                else: packs08.remove(db,name)
            return self.reply(packs08.inventory(bot.packs))
        if action == 'due':
            return self.reply(dict(due=due_reminders(bot.db,session)))
        if action == 'evaluate':
            from tempfile import TemporaryDirectory
            version = req['version']
            if version not in studio.status()['versions']:
                return self.reply(dict(error='Select a completed run'),400)
            folder = TemporaryDirectory()
            try:
                token = evaluation_jobs.start_evaluation(session, folder,
                            studio.root/(version+'.npz'), Path('evaluation.jsonl'))
            except Exception:
                folder.cleanup()
                raise
            return self.reply(dict(job=token), 202)
        if action in ('compare', 'embedLibrary', 'index'):
            from tempfile import TemporaryDirectory
            if action == 'compare':
                names = req['names']
                versions = studio.status()['versions']
                if len(names) != 2 or any(name not in versions for name in names):
                    raise ValueError('Choose two completed runs')
                if not isinstance(req['reference'], str):
                    raise ValueError('Choose reference text')
            if action == 'index':
                name = Path(req['name']).name
                if Path(name).suffix.lower() not in ('.txt', '.md'):
                    raise ValueError('Select a .txt or .md file')
                if not isinstance(req['content'], str):
                    raise ValueError('Expected document text')
            folder = TemporaryDirectory()
            try:
                if action == 'compare':
                    (Path(folder.name) / 'upload').write_text(req['reference'], encoding='utf8')
                    token = analysis_jobs.start_comparison(session, folder,
                                [studio.root / (name + '.npz') for name in names])
                elif action == 'embedLibrary':
                    token = analysis_jobs.start_embeddings(session, folder, bot.db)
                else:
                    (Path(folder.name) / 'upload').write_text(req['content'], encoding='utf8')
                    token = analysis_jobs.start_index(session, folder, studio.root,
                                cfg['studio_index'], name, bool(req.get('semantic')))
            except Exception:
                folder.cleanup()
                raise
            return self.reply(dict(job=token), 202)
        if action == 'readingExamples':
            from reader import examples
            return self.reply(dict(content='\n'.join(json.dumps(row,ensure_ascii=False) for row in examples(bot.db,session))))
        if action == 'feedback':
            with closing(database.connect(bot.db)) as db:
                rows = []
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='facts'").fetchone():
                    rows = db.execute('SELECT question,answer FROM facts WHERE session=? ORDER BY question',(session,))
                if req.get('encoding')=='chat':
                    return self.reply(dict(content='\n'.join(json.dumps(dict(user=q,assistant=a)) for q,a in rows)))
                return self.reply(dict(content='\n\n'.join(f'User: {q}\nPi: {a}' for q,a in rows)))
        if action in ('train','stop','resume','profile'):
            studio.action(req)
            return self.reply(studio.status())
        route = ''
        if action in ('ask','listen'):
            if args.preview and req['model'] == 'Auto':
                raise ValueError('Auto model selection is unavailable in shared preview. Choose a model explicitly.')
            text = listen_with_wake_paused(bot) if action=='listen' else req['text']
            started = perf_counter()
            if req['model'] == 'Auto' and req.get('routing_id'):
                route, answer = bot.ask(text, session, req['model'], req['profile'], routing_id=req['routing_id'])
            else:
                route, answer = bot.ask(text, session, req['model'], req['profile'])
            elapsed = perf_counter()-started
            timings.append(round(elapsed*1000,2))
            metrics_export.ASKS.record(elapsed)
            del timings[:-60]
            if req.get('speak') and cfg.get('speaker'):
                speak_with_wake_paused(answer)
        if action == 'clear':
            history(bot.db, session, clear=True)
            try:
                import icm_memory
                icm_memory.clear(cfg.get('icm_root'), session)
            except Exception:
                pass
        from memory import history_page
        page = history_page(bot.db, session)
        routing = getattr(bot, 'chat_routing', None) if route else None
        extra = {'routing':routing} if isinstance(routing, dict) else {}
        self.reply(dict(**page, route=route, token_probability=bot.token_probability if route else None, **extra))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--preview', action='store_true')
    args = parser.parse_args()
    cfg = json.loads(Path('settings.json').read_text())
    ensure_default_profiles(cfg)
    # App settings (settings.json "environment") are applied before
    # anything reads the process environment, so the dashboard panel is
    # the control surface — no grove-local.cmd or service-unit editing
    # needed. A value saved in settings.json wins over the launch
    # environment; an invalid section is reported and ignored rather
    # than blocking startup. (cpu_policy already read its import-time
    # knobs above; those are marked restart in the panel.)
    applied_env, env_error = user_settings.apply_environment(cfg.get('environment'))
    if env_error:
        print('Grove App settings ignored: ' + env_error, flush=True)
    elif applied_env:
        print('Grove App settings applied: ' + ', '.join(sorted(applied_env)), flush=True)
    if cfg.get('coordinator_machine') not in (None, '__this__'):
        print('Note: the designated main Grove machine is ' + str(cfg['coordinator_machine'])
              + '; this dashboard is still running here. Start Grove on the designated'
              + ' machine and enroll this one as its worker to complete the move.', flush=True)
    preview_token = os.environ.get('GROVE_PREVIEW_TOKEN', '')
    if args.preview and not preview_token:
        parser.error('--preview requires GROVE_PREVIEW_TOKEN (dashboard App settings or launch environment); use a strong random password and HTTPS')
    if not args.preview:
        # One line in the console (the Windows launcher keeps it open) rather
        # than silently tuning a machine the operator did not ask to tune.
        hint = low_power.suggestion()
        if hint:
            print(hint, flush=True)
    if args.preview:
        cfg = dict(packs_db='preview-packs.db',index=False, models={'Tiny demo':'demo-preview.npz'} if Path('demo-preview.npz').exists() else {}, profiles={'Default':'','Brief':'','Evidence reader':'','Reference QA':cfg['profiles'].get('Reference QA','')}, knowledge={'raspberry pi':'A Raspberry Pi is a small single-board computer.', 'training':'Run tiny.py with --checkpoint state.npz to save progress.'})
        from qwen09 import register
        register(cfg)
        import teacher11
        teacher11.register(cfg)
        if os.access('grove',os.X_OK):
            manual = Path('models/Grove-Manuals-v0.21.grove')
            if manual.is_file():
                cfg['models']['Grove Manuals · v0.21 (experimental)'] = str(manual)
            for version in ('v0.8','v0.5','v0.4','v0.3','v0.2','v0.1'):
                for size in ('Lite','Micro','Nano','Standard','Plus','Distilled','Lite-Q4','Pocket','Reader','Facts'):
                    path = Path('models') / f'Grove-{size}-{version}.grove'
                    if path.is_file():
                        cfg['models'][f'Grove {size} · {version}'] = str(path)
    else:
        discover(cfg)
    root = Path('preview-data') if args.preview else resolve_data_root(cfg)
    cfg['studio_index'] = str(root/'documents.db')
    data_file_defaults(cfg, root)
    cfg['chat_routing_root'] = str(root.resolve())
    cfg['chat_runtime_root'] = str(root.resolve())
    cfg['icm_root'] = str((root / 'icm-memory').resolve())
    studio = Studio(root, cfg, args.preview)
    if not args.preview:
        from chat_model_setup import register
        register(cfg, root)
        # Start the managed runtime only when an inference request needs it.
        # Waiting for Ollama here blocks even the UI and local tools on boot.
    book_jobs = BookJobs(root=root/'book-jobs')
    evaluation_jobs = BookJobs(root=root/'evaluation-jobs')
    analysis_jobs = BookJobs(root=root/'analysis-jobs')
    chat_jobs = BookJobs(timeout=3600, root=root/'chat-model-jobs')
    if not args.preview and os.environ.get('GROVE_PROJECT_ROOT'):
        from code_workspace import CodeWorkspace
        code_workspace = CodeWorkspace(os.environ['GROVE_PROJECT_ROOT'])
    timings = []
    bot = Assistant(cfg, 'preview.db' if args.preview else assistant_db_path(root))

    def answer_after_wake():
        # Runs on the wake thread after the listener has released the microphone.
        # It takes the same lock as the chat and microphone routes, so no two
        # requests share the device or the resident model.
        started = perf_counter()
        with assistant_lock:
            text = bot.listen()
            route, answer = bot.ask(text, WAKE_SESSION, wake_listener.config.route_model,
                                    wake_listener.config.profile)
            touch = getattr(bot, 'touch_engine', None)
            if touch:
                touch()
        metrics_export.ASKS.record(perf_counter() - started)
        if cfg.get('speaker'):
            from devices import speak
            speak(answer)
        return {'text': text, 'route': route, 'answer': answer[:400]}

    if args.preview:
        wake_reason = 'The wake word is unavailable in shared preview.'
    elif pi_zero.enabled():
        wake_reason = wake_word.PI_ZERO_REASON
    else:
        wake_reason = None
    wake_listener = wake_word.make_listener(cfg, on_trigger=answer_after_wake, unavailable=wake_reason)
    if wake_listener.config.enabled:
        try:
            wake_listener.start()
        except wake_word.WakeWordError:
            pass  # the listener's state already carries the reason for the dashboard
    if not args.preview:
        # Best-effort host tuning: audit this machine and adjust performance
        # parameters (never privacy/permission switches). Failures are
        # reported on the console and never block startup.
        try:
            tuned = system_tuning.apply(Path('.'), data=root, live=lambda changes: [cfg.__setitem__('ollama_context', c['to']) for c in changes if c['key'] == 'ollama_context'])
            if tuned.get('changes'):
                print('Grove system tuning: ' + '; '.join(
                    c['key'] + ' ' + str(c['from']) + ' -> ' + str(c['to']) for c in tuned['changes']), flush=True)
        except Exception as error:
            print('System tuning skipped (' + type(error).__name__ + '); startup continues.', flush=True)
        try:
            # REA MCP session: load the stored legal acknowledgment once;
            # when active, autonomous mode has full REA access this run.
            mcp_state = rea_mcp.startup(cfg)
            if mcp_state.get('unlocked'):
                print('REA MCP session unlocked (stored legal acknowledgment active).', flush=True)
        except Exception as error:
            print('REA MCP startup skipped (' + type(error).__name__ + '); startup continues.', flush=True)
    from model_lifecycle import idle_seconds, start_reaper
    stop_reaper = start_reaper(bot, assistant_lock, idle_seconds())
    idle_runtime_enabled = not args.preview and autonomy_enabled()
    idle_stop = idle_thread = None
    if idle_runtime_enabled:
        from idle_autonomy import start
        def foreground_busy():
            if assistant_lock.locked():
                return True
            if not state_lock.acquire(blocking=False):
                return True
            try:
                if studio.status(details=False).get('running'):
                    return True
            finally:
                state_lock.release()
            return any(manager.busy() for manager in (book_jobs,evaluation_jobs,analysis_jobs,chat_jobs))
        idle_stop, idle_thread = start(Path(__file__).resolve().parent, root, busy=foreground_busy)
    elif not args.preview:
        print('Idle autonomy is off ('
              + ('Pi Zero W profile' if pi_zero.enabled() else 'GROVE_IDLE_AUTONOMY gate')
              + '); no idle jobs will start. Set GROVE_IDLE_AUTONOMY=1 to allow them.', flush=True)
    bind_host = '0.0.0.0' if args.preview else os.environ.get('GROVE_BIND_HOST', '127.0.0.1')
    if not args.preview and bind_host not in ('127.0.0.1', 'localhost', '::1') \
            and not (allowed_hosts() - LOOPBACK_HOSTS):
        # Every non-loopback request would be refused with 403 Invalid host.
        print('warning: GROVE_BIND_HOST is ' + bind_host + ' but GROVE_ALLOWED_HOSTS '
              'names no extra hosts, so network requests will be refused. '
              'List this Pi\'s names or use --lan in install-zero-w.sh.', flush=True)
    server = BoundedHTTPServer((bind_host, 8080), Handler)
    announcement = None
    try:
        import discovery
        if discovery.should_announce(bind_host, preview=args.preview):
            announcement = discovery.announce('coordinator', 8080)
            if announcement is not None:
                print('Grove coordinator announced via mDNS (_grove._tcp on port 8080).', flush=True)
    except Exception:
        announcement = None
    def _push_signature():
        parts = []
        for store in ('book-jobs', 'evaluation-jobs', 'analysis-jobs', 'chat-model-jobs'):
            base = root/store
            try:
                entries = sorted(base.iterdir(), key=lambda p: p.name)[:160]
            except OSError:
                continue
            for job in entries:
                try:
                    result_stat = (job/'worker-result.json').stat()
                    parts.append((store, job.name, result_stat.st_mtime_ns, result_stat.st_size))
                except OSError:
                    parts.append((store, job.name, 0, 0))
        return tuple(parts)
    push_watcher = push_server = None
    if not args.preview:
        # Side-port SSE push (push_events): wakes dashboard job polling the
        # moment a job state changes. An unavailable port = polling
        # fallback, never a startup failure. Preview keeps it off (its
        # basic-auth check cannot ride a cross-port EventSource anyway).
        push_hub = Hub()
        started_push = start_events_server(push_hub, events_host_allowed, bind_host)
        if started_push is not None:
            push_server, _push_thread = started_push
            push_watcher = RevisionWatcher(push_hub, _push_signature)
            push_watcher.start()
            print('Grove push events listening on port ' + str(push_server.server_address[1]) + '.', flush=True)
    try:
        server.serve_forever()
    finally:
        if announcement is not None:
            announcement.stop()
        stop_reaper.set()
        if idle_stop:
            idle_stop.set()
            idle_thread.join(timeout=5)
        if push_watcher is not None:
            push_watcher.stop()
        if push_server is not None:
            push_server.shutdown()
            push_server.server_close()
        server.server_close()
        # A request thread can still be finishing: do not release its engine.
        if assistant_lock.acquire(blocking=False):
            try:
                bot.release_engine()
            finally:
                assistant_lock.release()
