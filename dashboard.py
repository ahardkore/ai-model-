import argparse
import packs08
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from assistant import Assistant, history
from hardware import report
from workspace import project
from diagnostics import check, rss
from time import perf_counter
from studio import Studio
from tools import due_reminders
import sqlite3
from contextlib import closing
from worker import discover


def status():
    data = report()
    worker = getattr(getattr(bot.engine,'proc',None),'pid',None)
    data.update(resident=bot.loaded, worker_mib=rss(worker) if worker else None,
                server_mib=rss(os.getpid()), requests=timings)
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


class Handler(BaseHTTPRequestHandler):
    def reply(self, obj, code=200):
        html = isinstance(obj, bytes)
        self.send_response(code)
        self.send_header('Content-Type', 'text/html; charset=utf-8' if html else 'application/json')
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(obj if html else json.dumps(obj).encode())

    def do_GET(self):
        if self.path == '/':
            return self.reply(Path('dashboard.html').read_bytes())
        if self.path.startswith(('/export/', '/native/')):
            name = self.path[8:]
            native = self.path.startswith('/native/')
            if name not in studio.status()['versions']:
                return self.send_error(404)
            import shutil
            import tempfile
            path = studio.root/(name+'.npz')
            extension = 'grove' if native else 'npz'
            with tempfile.TemporaryFile() if native else path.open('rb') as file:
                if native:
                    from convert import export
                    export(path, file)
                    file.seek(0)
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
            state = studio.status()
            return self.reply(dict(**status(), studio=state, models=['Local tools', *cfg['models']], profiles=list(cfg['profiles']),
                                   mic=bool(cfg.get('vosk')), camera=bool(cfg.get('camera')), speaker=cfg.get('speaker')))
        self.send_error(404)

    def do_POST(self):
        if self.path not in ('/api','/book') or self.headers.get('X-Pi') != '1':
            return self.send_error(403)
        try:
            size = int(self.headers['Content-Length'])
            if self.path=='/book':
                from tempfile import TemporaryDirectory
                from urllib.parse import unquote
                from books import learn
                if not 0<size<=(4 if args.preview else 256)*1024*1024:
                    raise ValueError('Book size limit: 4 MiB preview, 256 MiB local dashboard. Use books.py for larger files.')
                session=unquote(self.headers['X-Session'])
                name=Path(unquote(self.headers['X-Book'])).name
                with TemporaryDirectory() as folder:
                    file=Path(folder)/'upload'
                    with file.open('wb') as stream:
                        while size:
                            data=self.rfile.read(min(size,65536))
                            if not data:
                                raise ValueError('Incomplete upload')
                            stream.write(data)
                            size-=len(data)
                    status=learn(bot.db,session,file,name,5000000 if args.preview else None)
                return self.reply(dict(message=status))
            if not 0 < size <= (8192 if args.preview else 16777216):
                raise ValueError('Request too large')
            req = json.loads(self.rfile.read(size))
            action, session = req['action'], req['session']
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
                from lab import evaluate
                version = req['version']
                if version not in studio.status()['versions']:
                    return self.reply(dict(error='Select a completed run'),400)
                cases = [json.loads(line) for line in Path('evaluation.jsonl').read_text().splitlines() if line.strip()]
                return self.reply(evaluate(studio.root/(version+'.npz'),cases))
            if action == 'compare':
                return self.reply(dict(scores=studio.compare(req)))
            if action == 'embedLibrary':
                from library_vectors import build
                from books import init
                with closing(sqlite3.connect(bot.db)) as db,db:
                    init(db)
                    message=build(db,session)
                return self.reply(dict(message=message))
            if action == 'readingExamples':
                from reader import examples
                return self.reply(dict(content='\n'.join(json.dumps(row,ensure_ascii=False) for row in examples(bot.db,session))))
            if action == 'feedback':
                with closing(sqlite3.connect(bot.db)) as db:
                    rows = []
                    if db.execute("SELECT 1 FROM sqlite_master WHERE name='facts'").fetchone():
                        rows = db.execute('SELECT question,answer FROM facts WHERE session=? ORDER BY question',(session,))
                    if req.get('encoding')=='chat':
                        return self.reply(dict(content='\n'.join(json.dumps(dict(user=q,assistant=a)) for q,a in rows)))
                    return self.reply(dict(content='\n\n'.join(f'User: {q}\nPi: {a}' for q,a in rows)))
            if action in ('train','stop','resume','index','profile'):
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
        except Exception as error:
            self.reply(dict(error=str(error)), 400)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--preview', action='store_true')
    args = parser.parse_args()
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
    timings = []
    bot = Assistant(cfg, 'preview.db' if args.preview else 'assistant.db')
    HTTPServer(('0.0.0.0' if args.preview else '127.0.0.1', 8080), Handler).serve_forever()
