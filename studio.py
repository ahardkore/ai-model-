"""One local trainer, versioned exports, and a resumable working checkpoint."""
import json
import os
try:
    import fcntl
except ImportError:  # Windows has no compatible flock/descriptor inheritance.
    fcntl = None
import re
import subprocess
import sys
from pathlib import Path
from time import monotonic, time_ns
from knowledge import rebuild


class Studio:
    def __init__(self, root, config, preview=False):
        self.root = Path(root)
        self.root.mkdir(exist_ok=True)
        self.cfg = config
        self.preview = preview
        self.job = None
        self._log_cache = None
        self.lineage = self.root/'lineage.json'
        self.state = self.root/'state.npz'
        self.log = self.root/'latest.log'
        self.options = self.root/'options.json'
        self.validation = self.root/'validation.txt'
        self.corpus = self.root/'corpus.txt'
        self.profiles = self.root/'profiles.json'
        if self.profiles.exists():
            config['profiles'].update(json.loads(self.profiles.read_text()))
        for path in sorted(self.root.glob('Run-*.npz')):
            config['models'][path.stem] = str(path)

    def recover(self):
        # Do not finalize a Linux trainer's work without its locking protocol.
        if fcntl is None:
            return
        # Multiple dashboard processes may notice the same marker at once.
        with (self.root / 'recovery.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self._recover_locked()

    def _recover_locked(self):
        # Each successful child leaves a durable marker. Finalization is
        # idempotent so it can be retried after a crash at any point.
        for marker in self.root.glob('Run-*.done'):
            name = marker.stem
            manifest = self.root / (name + '.job.json')
            if not manifest.exists():
                continue
            metadata = json.loads(manifest.read_text())
            pending = self.root / (name + '.partial')
            output = self.root / (name + '.npz')
            best = self.root / (name + '.best')
            best_path = self.root / (name + '-best.npz')
            if pending.exists():
                pending.replace(output)
            if not output.exists():
                continue
            if best.exists():
                best.replace(best_path)
            records = self.records()
            records[name] = metadata
            self.cfg['models'][name] = str(output)
            if best_path.exists():
                records[best_path.stem] = dict(metadata, best=True)
                self.cfg['models'][best_path.stem] = str(best_path)
            temp = self.lineage.with_suffix('.json.tmp')
            temp.write_text(json.dumps(records))
            temp.replace(self.lineage)
            # Remove the marker first: a leftover manifest is harmless.
            marker.unlink()
            manifest.unlink(missing_ok=True)

    def _training_locked(self):
        if fcntl is None:
            return False
        with (self.root / 'training.lock').open('a') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
            fcntl.flock(lock, fcntl.LOCK_UN)
            return False

    def status(self):
        owned_running = self.job is not None and self.job.poll() is None
        running = owned_running or self._training_locked()
        if self.job and not owned_running:
            if self.job.returncode:
                self.manifest.unlink(missing_ok=True)
            self.job = None
        self.recover()
        last, losses, validation = self._log_status()
        versions = [p.stem for p in sorted(self.root.glob('Run-*.npz'), reverse=True)]
        for name in versions:
            self.cfg['models'][name] = str(self.root / (name + '.npz'))
        return dict(records=self.records(), validation=[row[:] for row in validation], running=running, can_stop=owned_running, resume=self.state.exists(), losses=[row[:] for row in losses],
                    last=last, preview=self.preview, versions=versions)

    def _log_status(self):
        # Polling an unchanged multi-megabyte log should not repeatedly parse
        # its tail. Keep the same 1 MiB bound and invalidate on replacement,
        # truncation, or modification. Refresh at least every six seconds for
        # filesystems whose timestamps cannot distinguish rapid same-size writes.
        def signature(stat):
            return (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
        try:
            with self.log.open('rb') as log:
                before = signature(os.fstat(log.fileno()))
                if (self._log_cache and self._log_cache[0] == before
                        and monotonic() - self._log_cache[2] < 6):
                    return self._log_cache[1]
                size = before[2]
                log.seek(max(0, size - 1024 * 1024))
                data = log.read(1024 * 1024)
                after = signature(os.fstat(log.fileno()))
        except FileNotFoundError:
            self._log_cache = None
            return '', [], []
        if size > 1024 * 1024:
            data = data.partition(b'\n')[2]  # discard a partial line
        lines = data.decode('utf-8', errors='replace').splitlines()
        losses = [list(map(float, m.groups())) for line in lines
                  if (m := re.match(r'step (\d+): training loss ([\d.]+)', line))]
        validation = [list(map(float, m.groups())) for line in lines
                      if (m := re.match(r'step (\d+): .*validation loss ([\d.]+)', line))]
        result = (lines[-1] if lines else '', losses[-100:], validation[-100:])
        self._log_cache = (before, result, monotonic()) if before == after else None
        return result

    def records(self):
        return json.loads(self.lineage.read_text()) if self.lineage.exists() else {}

    def compare(self, req):
        from compare import compare
        versions = self.status()['versions']
        names = req['names']
        if len(names)!=2 or any(name not in versions for name in names):
            raise ValueError('Choose two completed runs')
        paths = [self.root/(name+'.npz') for name in names]
        scores = compare(paths, req['reference'])
        for score in scores:
            score['model'] = Path(score['model']).stem
        return scores

    def action(self, req):
        action = req['action']
        if fcntl is None and action != 'profile':
            raise ValueError('Studio training is not supported on Windows yet; existing models and checkpoints were not changed.')
        status = self.status()
        if action == 'stop':
            if status['running'] and not self.job:
                raise ValueError('Training was started by another dashboard; wait for it to finish')
            if self.job:
                self.job.terminate()
                self.job.wait()
                with self.log.open('a') as file:
                    print('Stopped', file=file)
            return
        if status['running']:
            raise ValueError('Training is already in progress')
        if action == 'profile':
            profiles = json.loads(self.profiles.read_text()) if self.profiles.exists() else {}
            profiles[req['name']] = req['content']
            self.profiles.write_text(json.dumps(profiles))
            self.cfg['profiles'].update(profiles)
            return
        if action == 'index':
            docs = self.root/'documents'
            docs.mkdir(exist_ok=True)
            name = Path(req['name']).name
            if Path(name).suffix.lower() not in ('.txt','.md'):
                raise ValueError('Select a .txt or .md file')
            (docs/name).write_text(req['content'], encoding='utf8')
            rebuild(docs, self.cfg.get('studio_index') or self.cfg['index'], bool(req.get('semantic')))
            return
        # Keep this lock in the trainer process too, so a restarted dashboard
        # cannot replace its corpus or checkpoint while it is still running.
        with (self.root / 'training.lock').open('a') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError('Training is already in progress') from None
            self._start(req, status, lock.fileno())

    def _start(self, req, status, lock_fd):
        steps = int(req['steps'])
        if steps < 1:
            raise ValueError('Enter a positive step count')
        if self.preview:
            steps = min(steps, 2000)
        resume = req['action'] == 'resume'
        if resume:
            if not status['resume']:
                raise ValueError('No checkpoint yet')
            params = json.loads(self.options.read_text())
        else:
            params = {k:int(req[k]) for k in ('width','heads','layers','context','merges')}
            params['kv-heads'] = int(req.get('kv',params['heads']))
            params['modern'] = bool(req.get('modern'))
            params['rope'] = bool(req.get('rope'))
            if self.preview:
                params = dict(width=32, heads=4, layers=1, context=32, merges=0)
            if min(params[k] for k in ('width','heads','layers','context'))<1 or params['width']%params['heads'] or params['merges']<0:
                raise ValueError('Check dimensions and head count')
            kv = params.get('kv-heads', params['heads'])
            if kv < 1 or params['heads'] % kv or (params.get('rope') and (params['width']//params['heads']) % 2):
                raise ValueError('KV heads must divide heads. RoPE needs an even head dimension.')
            if req.get('encoding') in ('byte','chat'):
                params[req['encoding']] = True
            corpus = req.get('content') or Path('conversations.jsonl' if params.get('chat') else 'example.txt').read_text()
            if len(corpus)<2:
                raise ValueError('Need at least two characters')
            heldout = req.get('validation','')
            parent = req.get('parent')
            if parent:
                if parent not in status['versions']:
                    raise ValueError('Select a completed base model')
                params = {'base':str(self.root/(parent+'.npz')), 'learning-rate':float(req.get('rate',.0003))}
                if not 0 < params['learning-rate'] < float('inf'):
                    raise ValueError('Learning rate must be positive')
            if heldout and ((not parent and not params.get('chat') and not params.get('byte') and set(heldout)-set(corpus)) or heldout.strip()==corpus.strip()):
                raise ValueError('Use separate validation text with known characters')
            self.validation.write_text(heldout, encoding='utf8')
            self.state.unlink(missing_ok=True)
            self.corpus.write_text(corpus, encoding='utf8')
            self.options.write_text(json.dumps(params))
        self.output = self.root/f'Run-{time_ns()}.npz'
        self.best = self.output.with_suffix('.best')
        self.metadata = dict(parent=Path(params['base']).stem if 'base' in params else '',
                             steps=steps, resumed=resume, rate=params.get('learning-rate',.003))
        self.pending = self.output.with_suffix('.partial')
        self.manifest = self.root / (self.output.stem + '.job.json')
        marker = self.root / (self.output.stem + '.done')
        self.manifest.write_text(json.dumps(self.metadata))
        command = [sys.executable, '-u', str(Path(__file__).with_name('studio_train.py')), str(marker), str(self.corpus), str(self.pending),
                   '--int8', '--checkpoint', str(self.state), '--steps', str(steps)]
        if self.validation.exists() and self.validation.stat().st_size:
            command.extend(['--validation', str(self.validation), '--best', str(self.best)])
        for name, value in params.items():
            if isinstance(value, bool):
                if value:
                    command.append('--'+name)
            else:
                command.extend(['--'+name, str(value)])
        if resume:
            command.append('--resume')
        with self.log.open('w') as log:
            self.job = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, pass_fds=(lock_fd,))
