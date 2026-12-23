"""Private SQLite records for bounded autonomy, not an execution authority."""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import time


UNRESOLVED_DISPATCH = frozenset(('submitting','queued','running','unknown'))


class DispatchBusy(ValueError):
    pass


@contextmanager
def dispatch_lock(root, worker):
    """Serialize coordinator operations for a registered worker across processes."""
    import file_locks as fcntl
    import re
    if not isinstance(worker,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,40}',worker):
        raise ValueError('Invalid registered worker ID')
    with (Path(root)/('dispatch-'+worker+'.lock')).open('a') as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise DispatchBusy('A coordinator operation is already active for this worker') from None
        yield


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


class Store:
    def __init__(self, root, readonly=False):
        self.root = Path(root)
        self.readonly=readonly
        self.path = self.root/'autonomy.sqlite3'
        if readonly:return
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = self.root/'autonomy.sqlite3'
        # SQLite creates files according to umask; precreate privately.
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
        os.close(fd)
        with self.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS records (category TEXT, id TEXT, data TEXT NOT NULL, PRIMARY KEY(category,id))')
            # A separate small index keeps old unresolved work visible even
            # after the display/history window has filled with terminal jobs.
            exists=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='pending_dispatch'").fetchone()
            if not exists:
                db.execute('CREATE TABLE pending_dispatch (id TEXT PRIMARY KEY)')
                for identifier,raw in db.execute('SELECT id,data FROM records WHERE category=?',('dispatch',)):
                    if json.loads(raw).get('state') in UNRESOLVED_DISPATCH:
                        db.execute('INSERT INTO pending_dispatch VALUES (?)',(identifier,))
            indexed=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='worker_job_index'").fetchone()
            if not indexed:
                db.execute('CREATE TABLE worker_job_index (id TEXT PRIMARY KEY,state TEXT NOT NULL,fingerprint TEXT NOT NULL,summary TEXT NOT NULL)')
                # Stream legacy receipts once; do not retain result bodies.
                for identifier,raw in db.execute('SELECT id,data FROM records WHERE category=?',('job',)):
                    data=json.loads(raw)
                    db.execute('INSERT INTO worker_job_index VALUES (?,?,?,?)',
                               (identifier,data['state'],data['fingerprint'],self.job_summary(data)))
            columns={row[1] for row in db.execute('PRAGMA table_info(worker_job_index)')}
            if 'summary' not in columns:
                db.execute('ALTER TABLE worker_job_index ADD COLUMN summary TEXT')
                for identifier,raw in db.execute("SELECT id,data FROM records WHERE category='job'"):
                    db.execute('UPDATE worker_job_index SET summary=? WHERE id=?',(self.job_summary(json.loads(raw)),identifier))
            db.execute('CREATE INDEX IF NOT EXISTS worker_job_state ON worker_job_index(state)')

    @contextmanager
    def connect(self):
        db=None
        try:
            db = (sqlite3.connect(self.path.resolve().as_uri()+'?mode=ro',uri=True,timeout=5) if self.readonly
                  else sqlite3.connect(self.path, timeout=5))
            db.execute('BEGIN' if self.readonly else 'BEGIN IMMEDIATE')
            yield db
            db.commit()
        except sqlite3.Error as error:
            if db is not None:db.rollback()
            raise ValueError('Autonomy ledger unavailable; owner inspection required') from error
        except BaseException:
            if db is not None:db.rollback()
            raise
        finally:
            if db is not None:db.close()

    def get(self, category, identifier):
        if self.readonly and not self.path.exists():return None
        with self.connect() as db:
            row = db.execute('SELECT data FROM records WHERE category=? AND id=?', (category, identifier)).fetchone()
        return json.loads(row[0]) if row else None

    def put(self, category, identifier, data):
        with self.connect() as db:
            self.write(db, category, identifier, data)

    @staticmethod
    def write(db, category, identifier, data):
        db.execute('INSERT INTO records VALUES (?,?,?) ON CONFLICT(category,id) DO UPDATE SET data=excluded.data',
                   (category, identifier, json.dumps(data, allow_nan=False)))
        if category=='dispatch':
            if data.get('state') in UNRESOLVED_DISPATCH:
                db.execute('INSERT OR IGNORE INTO pending_dispatch VALUES (?)',(identifier,))
            else:
                db.execute('DELETE FROM pending_dispatch WHERE id=?',(identifier,))
        if category=='job':
            db.execute('INSERT INTO worker_job_index(id,state,fingerprint,summary) VALUES (?,?,?,?) ON CONFLICT(id) DO UPDATE SET state=excluded.state,fingerprint=excluded.fingerprint,summary=excluded.summary',
                       (identifier,data['state'],data['fingerprint'],Store.job_summary(data)))

    @staticmethod
    def job_summary(data):
        return json.dumps({key:data[key] for key in ('job_id','state','updated','error','owner_resolved','owner_resolution') if key in data},allow_nan=False)

    def compare_and_put(self, category, identifier, expected, data):
        """Publish only if the snapshot has not been changed by another owner."""
        with self.connect() as db:
            row=db.execute('SELECT data FROM records WHERE category=? AND id=?',(category,identifier)).fetchone()
            current=json.loads(row[0]) if row else None
            if current!=expected:return False
            self.write(db,category,identifier,data)
        return True

    def pending_dispatches(self, limit=1000, worker=None, workers=None):
        if type(limit) is not int or not 1<=limit<=1000:raise ValueError('Invalid pending receipt limit')
        if self.readonly and not self.path.exists():return []
        result=[]
        with self.connect() as db:
            indexed=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='pending_dispatch'").fetchone()
            # Read-only inspection of an older ledger must work without a
            # migration. Stream rather than truncating its terminal history.
            sql=('SELECT r.id,r.data FROM pending_dispatch p JOIN records r ON r.id=p.id '
                 "AND r.category='dispatch' ORDER BY r.rowid" if indexed else
                 "SELECT id,data FROM records WHERE category='dispatch' ORDER BY rowid")
            for identifier,raw in db.execute(sql):
                data=json.loads(raw)
                if data.get('state') not in UNRESOLVED_DISPATCH:continue
                if worker is not None and data.get('worker')!=worker:continue
                if workers is not None and data.get('worker') not in workers:continue
                result.append(dict(id=identifier,**data))
                if len(result)>=limit:break
        return result

    def rows(self, category, limit=100):
        if self.readonly and not self.path.exists():return []
        with self.connect() as db:
            rows = db.execute('SELECT id,data FROM records WHERE category=? ORDER BY rowid DESC LIMIT ?',
                              (category, min(1000, max(1, limit)))).fetchall()
        return [dict(id=row[0], **json.loads(row[1])) for row in rows]

    def reserve(self, limits, **amounts):
        """Atomic daily reservations. Charge before operations; never refund unknown work."""
        day = datetime.now(timezone.utc).date().isoformat()
        with self.connect() as db:
            row = db.execute('SELECT data FROM records WHERE category=? AND id=?', ('budget', day)).fetchone()
            used = json.loads(row[0]) if row else {}
            for key, amount in amounts.items():
                if type(amount) not in (int, float) or amount < 0:
                    raise ValueError('Invalid resource reservation')
                if key not in limits or used.get(key, 0)+amount > limits[key]:
                    raise ValueError('Daily autonomy budget exhausted: '+key)
            for key, amount in amounts.items():
                used[key] = used.get(key, 0)+amount
            self.write(db, 'budget', day, used)
        return used

    def failure(self, task, status, source_digest, origin='evaluation'):
        """Deduplicate metadata only: never retain output, user text, or prompts."""
        if type(status) is not int or status == 0:
            return None
        key = digest(dict(task=task, status=status, source=source_digest, origin=origin))
        with self.connect() as db:
            row = db.execute('SELECT data FROM records WHERE category=? AND id=?', ('regression', key)).fetchone()
            data = json.loads(row[0]) if row else dict(task_id=task, status=status, source_digest=source_digest,
                                                      origin=origin, count=0, state='proposed')
            data.update(count=data['count']+1, last_seen=time.time())
            self.write(db, 'regression', key, data)
        return key


    def intake_evaluation(self, report, event_id, failed=False):
        """Consume a completed evaluation once; retain fingerprints, never case text."""
        if not isinstance(report,dict):return []
        event=digest(event_id)
        source=digest(report.get('model','unavailable'))
        cases=report.get('results',[])
        if not isinstance(cases,list):raise ValueError('Invalid evaluation results')
        failures=[]
        if failed:failures.append(('evaluation-job-error',-1))
        for index,case in enumerate(cases[:1000]):
            if isinstance(case,dict) and case.get('passed') is False:
                identity=digest(dict(id=case.get('id'),prompt=case.get('prompt'),accept=case.get('accept'),index=index))
                failures.append(('evaluation:'+identity[:20],1))
        with self.connect() as db:
            if db.execute('SELECT 1 FROM records WHERE category=? AND id=?',('evaluation-seen',event)).fetchone():return []
            for task,status in failures:
                key=digest(dict(task=task,status=status,source=source,origin='model_evaluation'))
                existing=db.execute('SELECT data FROM records WHERE category=? AND id=?',('regression',key)).fetchone()
                previous=json.loads(existing[0]) if existing else {}
                self.write(db,'regression',key,dict(task_id=task,status=status,source_digest=source,
                    origin='model_evaluation',state='proposed',count=previous.get('count',0)+1,last_seen=time.time()))
            self.write(db,'evaluation-seen',event,dict(failures=len(failures)))
        return failures


class ArtifactCache:
    """Content-addressed immutable source/evidence cache; never executes cache entries."""
    def __init__(self, root):
        self.root = Path(root)/'artifact-cache'
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)

    def put(self, context, content):
        raw = json.dumps(content, sort_keys=True, allow_nan=False).encode()
        if len(raw) > 3*1024*1024:
            raise ValueError('Cache entry too large')
        key = digest(dict(schema=1, context=context, content=hashlib.sha256(raw).hexdigest()))
        from cluster_setup import private_json
        private_json(self.root/(key+'.json'), dict(context=context, content=content))
        return key

    def get(self, key, context):
        import re
        if not isinstance(key, str) or not re.fullmatch('[a-f0-9]{64}', key):
            raise ValueError('Invalid artifact key')
        path = self.root/(key+'.json')
        if not path.exists():
            return None
        if path.is_symlink() or path.stat().st_size > 4*1024*1024:
            raise ValueError('Invalid cache entry')
        data = json.loads(path.read_text())
        expected = digest(dict(schema=1, context=data['context'],
                               content=hashlib.sha256(json.dumps(data['content'], sort_keys=True, allow_nan=False).encode()).hexdigest()))
        if expected != key or data['context'] != context:
            raise ValueError('Cache integrity/context mismatch')
        return data['content']
