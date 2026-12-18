"""One local trainer, versioned exports, and a resumable working checkpoint."""
import json
import re
import subprocess
import sys
from pathlib import Path
from time import time_ns
from knowledge import rebuild


class Studio:
    def __init__(self, root, config, preview=False):
        self.root = Path(root)
        self.root.mkdir(exist_ok=True)
        self.cfg = config
        self.preview = preview
        self.job = None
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

    def status(self):
        running = self.job is not None and self.job.poll() is None
        if self.job and not running:
            if not self.job.returncode:
                self.pending.replace(self.output)
                self.cfg['models'][self.output.stem] = str(self.output)
                records = self.records()
                records[self.output.stem] = self.metadata
                if self.best.exists():
                    best_path = self.output.with_name(self.output.stem+'-best.npz')
                    self.best.replace(best_path)
                    self.cfg['models'][best_path.stem] = str(best_path)
                    records[best_path.stem] = dict(self.metadata, best=True)
                self.lineage.write_text(json.dumps(records))
            self.job = None
        lines = self.log.read_text().splitlines() if self.log.exists() else []
        losses = [list(map(float, m.groups())) for line in lines
                  if (m := re.match(r'step (\d+): training loss ([\d.]+)', line))]
        validation = [list(map(float, m.groups())) for line in lines
                      if (m := re.match(r'step (\d+): .*validation loss ([\d.]+)', line))]
        return dict(records=self.records(), validation=validation[-100:], running=running, resume=self.state.exists(), losses=losses[-100:],
                    last=lines[-1] if lines else '', preview=self.preview,
                    versions=[p.stem for p in sorted(self.root.glob('Run-*.npz'), reverse=True)])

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
        status = self.status()
        if action == 'stop':
            if self.job:
                self.job.terminate()
                self.job.wait()
                with self.log.open('a') as file:
                    print('Stopped', file=file)
            return
        if self.job:
            raise ValueError('Training is in progress')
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
        steps = int(req['steps'])
        if steps < 1:
            raise ValueError('Enter a positive step count')
        if self.preview:
            steps = min(steps, 2000)
        resume = action == 'resume'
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
        command = [sys.executable, '-u', str(Path(__file__).with_name('tiny.py')), str(self.corpus), str(self.pending),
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
            self.job = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT)
