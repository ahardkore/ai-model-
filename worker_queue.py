"""Durable bounded receipts. Unknown executions hold the entire worker queue."""
import json
import re
import sys
import threading
import time

from autonomy_store import Store, digest


# Receipts are kept for coordinator status checks. A board that serves jobs for
# months would otherwise reach the archive limit and refuse every new job until
# someone cleared it by hand. When the archive is full, the oldest finished
# receipts are pruned down to RECEIPT_KEEP. Queued, running and unknown receipts
# are never pruned, so no unresolved work is lost.
RECEIPT_LIMIT = 1000
RECEIPT_KEEP = 500


def job_id(value):
    if not isinstance(value, str) or not re.fullmatch('[a-f0-9]{32}', value):
        raise ValueError('Job ID must be 32 lowercase hex characters')
    return value


def resolve_worker_job(root, identifier):
    """Worker-local owner assertion: prior execution is stopped, not replayable.

    Not exposed as an HTTP/model tool. Caller must explicitly confirm stoppage.
    A failed receipt lets coordinators reconcile without inventing a result.
    """
    store=Store(root)
    job_id(identifier)
    with store.connect() as db:
        row=db.execute("SELECT data FROM records WHERE category='job' AND id=?",(identifier,)).fetchone()
        if row is None:raise ValueError('Unknown worker receipt')
        record=json.loads(row[0])
        if record['state']!='unknown':raise ValueError('Only unknown worker receipts can be resolved')
        record.update(state='failed',owner_resolved=True,owner_resolution='abandoned',updated=time.time(),
                      error='Owner confirmed prior execution stopped; no result recovered. No automatic replay.')
        record.pop('payload',None)
        store.write(db,'job',identifier,record)
    return dict(job_id=identifier,state='failed',owner_resolution='abandoned')


class WorkerQueue:
    def __init__(self, root, execute):
        self.store=Store(root)
        import file_locks as fcntl
        self.owner=(self.store.root/'queue-owner.lock').open('a')
        try:
            fcntl.flock(self.owner,fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.owner.close()
            raise ValueError('Another worker owns this queue') from None
        self.execute=execute
        self.lock=threading.Lock()
        self.closed=False
        self.degraded=False
        self._wakeup=threading.Event()
        try:
            self._recover_running()
            self._thread=threading.Thread(target=self._loop,name='grove-worker-queue',daemon=True)
            self._thread.start()
            self.wake()
        except BaseException:
            self.owner.close()
            raise

    def _recover_running(self):
        # At startup, or after persistence failure, no execution is active in
        # this single dispatcher. Never assume a previous external job stopped.
        with self.store.connect() as db:
            ids=[row[0] for row in db.execute("SELECT id FROM worker_job_index WHERE state='running'")]
            for identifier in ids:
                row=db.execute("SELECT data FROM records WHERE category='job' AND id=?",(identifier,)).fetchone()
                record=json.loads(row[0])
                record.update(state='unknown',updated=time.time(),
                              error='Execution outcome unknown; owner reconciliation required before queued work resumes.')
                self.store.write(db,'job',identifier,record)

    def status(self, identifier):
        job_id(identifier)
        with self.store.connect() as db:
            metadata=db.execute('SELECT state,summary FROM worker_job_index WHERE id=?',(identifier,)).fetchone()
        if metadata is None:return dict(job_id=identifier,state='not_found')
        if metadata[0]!='done':return json.loads(metadata[1])
        row=self.store.get('job',identifier)
        return {key:row[key] for key in ('job_id','state','result','error','updated','owner_resolved','owner_resolution') if key in row}

    def health(self):
        with self.store.connect() as db:
            counts=dict(db.execute('SELECT state,count(*) FROM worker_job_index GROUP BY state'))
        return dict(blocked_unknown=counts.get('unknown',0)>0,counts=counts,degraded=self.degraded)

    def submit(self, identifier, payload):
        if self.closed:raise ValueError('Worker queue is shutting down')
        job_id(identifier)
        fingerprint=digest(payload)
        with self.store.connect() as db:
            existing=db.execute('SELECT fingerprint FROM worker_job_index WHERE id=?',(identifier,)).fetchone()
            if existing:
                if existing[0]!=fingerprint:raise ValueError('Job ID already belongs to a different payload')
            else:
                counts=dict(db.execute('SELECT state,count(*) FROM worker_job_index GROUP BY state'))
                if counts.get('unknown',0):
                    raise ValueError('Worker has an unknown prior execution; owner reconciliation required')
                if counts.get('queued',0)+counts.get('running',0)>=32:raise ValueError('Worker queue is full')
                if sum(counts.values())>=RECEIPT_LIMIT:
                    self._prune(db)
                    counts=dict(db.execute('SELECT state,count(*) FROM worker_job_index GROUP BY state'))
                if sum(counts.values())>=RECEIPT_LIMIT:
                    raise ValueError('Worker receipt archive is full of unfinished jobs; try again later')
                self.store.write(db,'job',identifier,dict(job_id=identifier,state='queued',payload=payload,
                                                        fingerprint=fingerprint,updated=time.time()))
        self.wake()
        return self.status(identifier)

    @staticmethod
    def _prune(db):
        """Delete the oldest finished receipts beyond RECEIPT_KEEP (never unfinished ones)."""
        finished=db.execute("SELECT count(*) FROM worker_job_index WHERE state IN ('done','failed')").fetchone()[0]
        excess=finished-RECEIPT_KEEP
        if excess<=0:return 0
        ids=[row[0] for row in db.execute("SELECT id FROM worker_job_index WHERE state IN ('done','failed') "
                                          "ORDER BY rowid LIMIT ?",(excess,))]
        for identifier in ids:
            db.execute("DELETE FROM records WHERE category='job' AND id=?",(identifier,))
            db.execute('DELETE FROM worker_job_index WHERE id=?',(identifier,))
        return len(ids)

    def _claim(self):
        with self.store.connect() as db:
            if db.execute("SELECT 1 FROM worker_job_index WHERE state IN ('unknown','running') LIMIT 1").fetchone():
                return None
            row=db.execute("SELECT r.data FROM worker_job_index j JOIN records r ON r.id=j.id AND r.category='job' "
                           "WHERE j.state='queued' ORDER BY r.rowid LIMIT 1").fetchone()
            if row is None:return None
            record=json.loads(row[0])
            record.update(state='running',updated=time.time())
            self.store.write(db,'job',record['job_id'],record)
        return record

    def _loop(self):
        try:
            while not self.closed:
                # A local owner may resolve an unknown receipt in another
                # process. Recheck metadata every 15s, without thread churn.
                self._wakeup.wait(15)
                self._wakeup.clear()
                if self.closed:break
                try:
                    with self.lock:
                        self._recover_running()
                        while not self.closed:
                            row=self._claim()
                            if row is None:break
                            try:
                                row['result']=self.execute(row['payload'])
                                row['state']='done'
                            except Exception as error:
                                # Journal the error class only: messages may echo prompts or source.
                                print('grove-worker: job '+str(row.get('job_id'))+' failed ('+type(error).__name__+')',
                                      file=sys.stderr, flush=True)
                                row.update(state='failed',error='Worker execution failed; inspect worker locally. No automatic retry.')
                            row.pop('payload',None)
                            row['updated']=time.time()
                            self.store.put('job',row['job_id'],row)
                        self.degraded=False
                except (OSError,ValueError,KeyError,TypeError):
                    # If completion could not be published, next successful
                    # recovery marks it unknown and holds the queue, never replays.
                    self.degraded=True
        finally:
            self.owner.close()

    def close(self):
        self.closed=True
        self._wakeup.set()
        self._thread.join(timeout=2)
        # A running executor retains the ownership lock until it really exits.

    def wake(self):
        if not self.closed:self._wakeup.set()
