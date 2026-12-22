import argparse
import base64
import binascii
import hmac
from urllib.parse import urlsplit
import packs08
import json
import os
from cpu_policy import configure_cpu_threads
configure_cpu_threads()  # Before assistant.py imports NumPy.
import threading
import socket
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn
from pathlib import Path
from assistant import Assistant, history
from hardware import report
from workspace import project
from diagnostics import check, rss
from time import perf_counter, monotonic
from studio import Studio
from tools import due_reminders
import sqlite3
import database
from contextlib import closing
from worker import discover
from book_jobs import BookJobs

book_jobs = None
evaluation_jobs = None
analysis_jobs = None
chat_jobs = None
code_workspace = None
state_lock = threading.RLock()
assistant_lock = threading.Lock()
upload_slots = threading.BoundedSemaphore(2)


def status():
    data = report()
    worker = getattr(getattr(bot.engine,'proc',None),'pid',None)
    data.update(resident=bot.loaded, worker_mib=rss(worker) if worker else None,
                server_mib=rss(os.getpid()), requests=list(timings))
    data['load'] = round(os.getloadavg()[0], 2)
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
    def __init__(self, *args, **kwargs):
        self.slots = threading.BoundedSemaphore(8)
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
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
        host = self.headers.get('Host', '')
        if not args.preview and host not in ('localhost:8080', '127.0.0.1:8080', '[::1]:8080'):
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
        self.send_response(code)
        self.send_header('Content-Type', 'text/html; charset=utf-8' if html else 'application/json')
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(obj if html else json.dumps(obj).encode())

    def do_GET(self):
        if not self.authorized():
            return
        self.get_authorized()

    def get_authorized(self):
        if self.path == '/':
            return self.reply(Path('dashboard.html').read_bytes())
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
        if self.path == '/packs':
            return self.reply(packs08.inventory(bot.packs))
        if self.path == '/stem':
            from science07 import FORMULAS,BIO
            return self.reply(dict(formulas={name:dict(inputs=spec,unit=unit,rule=rule)
                                   for name,(spec,unit,rule,_) in FORMULAS.items()},biology=list(BIO)))
        if self.path == '/diagnostics':
            return self.reply(check(cfg,args.preview))
        if self.path == '/status':
            with state_lock:
                if not args.preview:
                    from chat_model_setup import register
                    register(cfg, studio.root)
                state = studio.status()
                payload = dict(**status(), studio=state, models=['Local tools', *cfg['models']], profiles=list(cfg['profiles']),
                               mic=bool(cfg.get('vosk')), camera=bool(cfg.get('camera')), speaker=cfg.get('speaker'))
            return self.reply(payload)
        self.send_error(404)

    def do_POST(self):
        if not self.authorized():
            return
        if self.path not in ('/api','/book','/prepare-training') or self.headers.get('X-Pi') != '1':
            return self.send_error(403)
        try:
            size = int(self.headers['Content-Length'])
            if self.path in ('/book','/prepare-training'):
                preparing = self.path == '/prepare-training'
                if preparing and args.preview:
                    raise ValueError('Training document preparation is disabled in shared preview')
                from tempfile import TemporaryDirectory
                from urllib.parse import unquote
                if not 0<size<=(4 if args.preview else 256)*1024*1024:
                    raise ValueError('Book size limit: 4 MiB preview, 256 MiB local dashboard. Use books.py for larger files.')
                session=unquote(self.headers['X-Session'])
                name=Path(unquote(self.headers['X-Book'])).name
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
            if not 0 < size <= (8192 if args.preview else 16777216):
                raise ValueError('Request too large')
            from io import BytesIO
            body = BytesIO()
            self.read_body(size, body)
            req = json.loads(body.getvalue())
            action = req.get('action')
            if action in ('analysisJob', 'cancelAnalysisJob', 'evaluationJob', 'cancelEvaluationJob',
                          'bookJob', 'cancelBookJob', 'chatModelJob', 'cancelChatModelJob', 'due'):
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
                        if action in ('ask','listen','writePassage','codeDraft','codeDraftBatch','codeImprove','codeExplain'):
                            touch = getattr(bot, 'touch_engine', None)
                            if touch:
                                touch()
                    finally:
                        assistant_lock.release()
        except database.DatabaseBusy as error:
            self.reply(dict(error=str(error)), 503)
        except Exception as error:
            self.reply(dict(error=str(error)), 400)

    def dispatch(self, req):
        action, session = req['action'], req['session']
        if action == 'releaseModel':
            if args.preview:
                raise ValueError('Model release is disabled in shared preview')
            bot.release_engine()
            from devices import release_speech_model
            release_speech_model()
            return self.reply(dict(message='Local inference and cached speech models released. Ollama models use their own keep-alive policy. No model files or conversations were deleted.'))
        # A finished setup can outlive its initiating tab. Restart Grove's
        # runtime on demand if the setup worker or prior dashboard stopped it.
        if not args.preview and action in ('ask', 'writePassage', 'codeDraft', 'codeDraftBatch', 'codeImprove', 'codeExplain'):
            import chat_model_setup
            model = req.get('model')
            if isinstance(model, str) and any(model == name and cfg['models'].get(name) == 'ollama:' + tag
                                              for name, tag in chat_model_setup.MODELS.values()):
                import grove_ollama
                grove_ollama.ensure(studio.root)
        if action in ('setupChatModel', 'chatModelJob', 'cancelChatModelJob'):
            if args.preview:
                raise ValueError('Model setup is disabled in shared preview.')
            if action == 'setupChatModel':
                from chat_model_setup import MODELS
                from tempfile import TemporaryDirectory
                model = req.get('model_size')
                if not isinstance(model, str) or model not in MODELS:
                    raise ValueError('Choose a supported model size.')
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
        if action in ('codeInfo', 'codeRead', 'codeDraft', 'codeDraftBatch', 'codeFiles', 'codeRun', 'codeRunDraft', 'codeRecover', 'codeInspect', 'codeExplain', 'codeApply', 'codeDiscard', 'codeRevise', 'codeImprove'):
            if args.preview or code_workspace is None:
                raise ValueError('Coding workspace is disabled. An administrator must configure GROVE_PROJECT_ROOT on the local dashboard.')
            if action == 'codeInfo':
                from code_runner import available
                ready, detail = available()
                return self.reply(dict(root=str(code_workspace.root), test_ready=ready, test_detail=detail if not ready else 'Configured; image and Docker will be checked when run.'))
            if action == 'codeFiles':
                return self.reply(code_workspace.list_files())
            if action == 'codeRecover':
                return self.reply(code_workspace.recover_proposals(session, req.get('proposals')))
            if action == 'codeInspect':
                return self.reply(code_workspace.inspect(req.get('path'), req.get('strings', False), req.get('source', False)))
            if action == 'codeExplain':
                answer = bot.explain_code_inspection(req.get('model'), req.get('report'), req.get('question', ''))
                return self.reply(dict(answer=answer))
            if action == 'codeRun':
                from code_runner import run_tests
                return self.reply(run_tests(code_workspace))
            if action == 'codeRunDraft':
                from code_runner import run_tests
                drafts = code_workspace.draft_changes(session, req.get('proposals'))
                return self.reply(run_tests(code_workspace, drafts=drafts))
            if action == 'codeDraftBatch':
                targets, references = req.get('paths'), req.get('references', [])
                if not isinstance(targets, list) or not 1 <= len(targets) <= 8 or not all(isinstance(x, str) for x in targets) or len(set(targets)) != len(targets):
                    raise ValueError('Choose one to eight unique target paths.')
                if not isinstance(references, list) or len(references) > 8 or not all(isinstance(x, str) for x in references) or len(set(references)) != len(references) or set(references) & set(targets):
                    raise ValueError('Choose up to eight unique reference paths, separate from targets.')
                originals = {path: code_workspace.read(path) for path in targets}
                context = {path: code_workspace.read(path) for path in references}
                if any(text is None for text in context.values()):
                    raise ValueError('Reference files must already exist.')
                result = bot.propose_code_batch(req.get('model'), req.get('request'), originals, context)
                changes = [(name, originals[name], result[name]) for name in targets]
                return self.reply(dict(proposals=code_workspace.propose_batch(session, changes)))
            if action == 'codeRead':
                content = code_workspace.read(req.get('path'))
                return self.reply(dict(exists=content is not None, content=content))
            if action == 'codeDraft':
                name = req.get('path')
                before = code_workspace.read(name)
                content = bot.propose_code(req.get('model'), name, req.get('request'), before)
                return self.reply(code_workspace.propose(session, name, before, content))
            if action == 'codeRevise':
                return self.reply(code_workspace.revise(session, req.get('proposal'), req.get('content')))
            if action == 'codeImprove':
                token, feedback = req.get('proposal'), req.get('feedback')
                if not isinstance(feedback, str) or not feedback.strip() or len(feedback) > 4000:
                    raise ValueError('Describe the revision (up to 4,000 characters).')
                item = code_workspace.get_proposal(session, token)
                _, _, name, before, draft = item
                if code_workspace.read(name) != before:
                    raise ValueError('The file changed since review. Make a new proposal before applying.')
                request = 'Revise the proposed draft according to this feedback: ' + feedback
                content = bot.propose_code(req.get('model'), name, request, draft)
                return self.reply(code_workspace.revise(session, token, content))
            if action == 'codeApply':
                return self.reply(dict(path=code_workspace.apply(session, req.get('proposal'))))
            code_workspace.discard(session, req.get('proposal'))
            return self.reply(dict(discarded=True))
        if action in ('analysisJob','cancelAnalysisJob'):
            return self.reply(analysis_jobs.get(req['job'], session, cancel=action == 'cancelAnalysisJob'))
        if action in ('evaluationJob','cancelEvaluationJob'):
            return self.reply(evaluation_jobs.get(req['job'], session, cancel=action == 'cancelEvaluationJob'))
        if action in ('bookJob','cancelBookJob'):
            return self.reply(book_jobs.get(req['job'], session, cancel=action == 'cancelBookJob'))
        if action in ('project','saveEntry','removeEntry','addTask','toggleTask','removeTurn','backup','restore'):
            return self.reply(project(bot.db, session, req))
        if action in ('installPack','removePack'):
            name=req['slug']
            if name not in packs08.CATALOG:
                raise ValueError('Manage custom packs with packs08.py')
            with packs08.connect(bot.packs) as db:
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
            text = bot.listen() if action=='listen' else req['text']
            started = perf_counter()
            route, answer = bot.ask(text, session, req['model'], req['profile'])
            timings.append(round((perf_counter()-started)*1000,2))
            del timings[:-60]
            if req.get('speak') and cfg.get('speaker'):
                from devices import speak
                speak(answer)
        turns = history(bot.db, session, clear=action=='clear')
        self.reply(dict(turns=turns[::-1], route=route, token_probability=bot.token_probability if route else None))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--preview', action='store_true')
    args = parser.parse_args()
    preview_token = os.environ.get('GROVE_PREVIEW_TOKEN', '')
    if args.preview and not preview_token:
        parser.error('--preview requires GROVE_PREVIEW_TOKEN; use a strong random password and HTTPS')
    cfg = json.loads(Path('settings.json').read_text())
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
    cfg['profiles'].setdefault('Evidence reader', '')
    root = Path('preview-data' if args.preview else 'grove-data')
    cfg['studio_index'] = str(root/'documents.db')
    studio = Studio(root, cfg, args.preview)
    if not args.preview:
        from chat_model_setup import register
        register(cfg, root)
        if (root / 'chat-model.json').is_file():
            try:
                import grove_ollama
                grove_ollama.ensure(root)
            except Exception as error:
                print('Grove chat runtime could not start:', error, flush=True)
    book_jobs = BookJobs(root=root/'book-jobs')
    evaluation_jobs = BookJobs(root=root/'evaluation-jobs')
    analysis_jobs = BookJobs(root=root/'analysis-jobs')
    chat_jobs = BookJobs(timeout=3600, root=root/'chat-model-jobs')
    if not args.preview and os.environ.get('GROVE_PROJECT_ROOT'):
        from code_workspace import CodeWorkspace
        code_workspace = CodeWorkspace(os.environ['GROVE_PROJECT_ROOT'])
    timings = []
    bot = Assistant(cfg, 'preview.db' if args.preview else 'assistant.db')
    from model_lifecycle import idle_seconds, start_reaper
    stop_reaper = start_reaper(bot, assistant_lock, idle_seconds())
    server = BoundedHTTPServer(('0.0.0.0' if args.preview else '127.0.0.1', 8080), Handler)
    try:
        server.serve_forever()
    finally:
        stop_reaper.set()
        server.server_close()
        # A request thread can still be finishing: do not release its engine.
        if assistant_lock.acquire(blocking=False):
            try:
                bot.release_engine()
            finally:
                assistant_lock.release()
