"""Explicit worker inventory and bounded, authenticated cluster job dispatch.

No discovery, enrollment from model output, shell execution or job retries.
"""
import http.client
import json
import os
from pathlib import Path
import re
import socket
import ssl
import threading
import time
import uuid
from urllib.parse import urlsplit

from autonomy_control import checkpoint, OwnerPaused


def load_inventory(path):
    with Path(path).open('rb') as stream:raw=stream.read(65537)
    if len(raw)>65536:raise ValueError('Worker inventory is too large')
    data=json.loads(raw)
    workers=data.get('workers') if isinstance(data,dict) else None
    if not isinstance(workers,list) or not 1<=len(workers)<=16:
        raise ValueError('Register 1–16 worker agents explicitly')
    seen=set()
    for row in workers:
        if not isinstance(row,dict) or not re.fullmatch(r'[A-Za-z0-9_-]{1,40}',str(row.get('id',''))):
            raise ValueError('Each worker needs a short id')
        if row['id'] in seen:raise ValueError('Duplicate worker id')
        seen.add(row['id'])
        if not isinstance(row.get('url'),str):raise ValueError('Worker needs a URL')
        url=urlsplit(row['url'])
        if (url.scheme not in ('http','https') or not url.hostname or url.username or url.password
                or url.query or url.fragment or url.path not in ('','/')):
            raise ValueError('Use a worker origin URL without credentials, path or query')
        if url.scheme=='http' and url.hostname not in ('127.0.0.1','::1','localhost'):
            raise ValueError('Remote workers require verified HTTPS')
        if not re.fullmatch(r'[A-Z_][A-Z0-9_]*',str(row.get('token_env',''))):
            raise ValueError('Specify the token environment variable name, never the token itself')
        if 'ca_file' in row and not isinstance(row['ca_file'],str):
            raise ValueError('ca_file must be a local trust-store path')
    return workers


def worker_token(name):
    token=os.environ.get(name)
    if token is not None:
        return token
    # Enrollment file format is data, never sourced/evaluated as shell code.
    path=Path.home()/'.config/grove/cluster.env'
    try:
        with path.open('r') as stream:
            raw=stream.read(16385)
        if len(raw)>16384:raise ValueError('Private credential store too large')
        for line in raw.splitlines():
            if line.startswith(name+'='):
                return line.split('=',1)[1]
    except FileNotFoundError:
        pass
    return ''


class WorkerConnectionError(ValueError):
    def __init__(self, code, message):
        self.code=code
        super().__init__(message)


def clamp_budget(job, advertised):
    """Ask a worker for no more output than it says it can send.

    A worker that advertises max_output (a Pi Zero W decoder does) would otherwise
    generate a long reply only to cut it. Workers that do not advertise a limit are
    unchanged.
    """
    if type(advertised) is not int or advertised < 1:
        return job
    requested=job.get('max_tokens')
    if requested is None:
        requested=2048
    job=dict(job,max_tokens=min(requested,advertised))
    return job


class Cluster:
    def __init__(self, inventory, state):
        self.workers=load_inventory(inventory)
        self.state=Path(state)
        self.on_event=lambda *args:None
        self.requirements={}
        from autonomy_store import Store
        self.store=Store(self.state)

    def request(self, worker, path, job=None, monitor=False):
        readonly = path == '/v1/capabilities' or re.fullmatch(r'/v1/jobs/[a-f0-9]{32}',path)
        if not (monitor and readonly and job is None):
            checkpoint(self.state)
        url=urlsplit(worker['url'])
        token=worker_token(worker['token_env'])
        if len(token)<32 or not token.isascii() or any(c.isspace() for c in token):
            raise WorkerConnectionError('authentication','Worker credential is missing or invalid')
        timeout=240 if job is not None else 8
        if url.scheme=='https':
            try:
                context=ssl.create_default_context(cafile=worker.get('ca_file'))
            except (OSError,ValueError):
                raise WorkerConnectionError('certificate','Worker trust-store configuration is unreadable or invalid') from None
            connection=http.client.HTTPSConnection(url.hostname,url.port,timeout=timeout, context=context)
        else:
            connection=http.client.HTTPConnection(url.hostname,url.port,timeout=timeout)
        # Do not let DNS resolution evade the connect timeout.
        from internet import bounded_connection
        connection._create_connection=bounded_connection
        response_socket=[None]
        expired=threading.Event()
        def expire():
            expired.set()
            sock=connection.sock or response_socket[0]
            if sock:
                try:sock.shutdown(socket.SHUT_RDWR)
                except OSError:pass
            connection.close()
        timer=threading.Timer(timeout,expire);timer.daemon=True;timer.start()
        try:
            payload=json.dumps(job,allow_nan=False).encode() if job is not None else None
            if payload is not None and len(payload)>3*1024*1024:
                raise ValueError('Serialized cluster job exceeds 3 MiB')
            connection.request('POST' if job is not None else 'GET',path,payload,
                               {'Authorization':'Bearer '+token,'Content-Type':'application/json','Accept-Encoding':'identity'})
            response=connection.getresponse()
            if response.status in (401,403):
                raise WorkerConnectionError('authentication','Worker rejected authentication')
            response_socket[0]=getattr(getattr(getattr(response,'fp',None),'raw',None),'_sock',None)
            raw=response.read(1024*1024+1)
            if expired.is_set() or len(raw)>1024*1024:raise ValueError('Worker response timed out or exceeded its limit')
            data=json.loads(raw)
            if response.status!=200 or not isinstance(data,dict) or data.get('error'):
                raise ValueError('Worker rejected the request; inspect its local status')
            return data
        except WorkerConnectionError:
            raise
        except ssl.SSLCertVerificationError:
            raise WorkerConnectionError('certificate','Worker certificate verification failed; check trust, name and expiry') from None
        except ssl.SSLError:
            raise WorkerConnectionError('certificate','Worker TLS handshake failed') from None
        except (TimeoutError,socket.timeout):
            raise WorkerConnectionError('timeout','Worker timed out; job completion may be uncertain. No automatic retry.') from None
        except (OSError,http.client.HTTPException):
            raise WorkerConnectionError('offline','Cannot reach worker; check its address, service and firewall. No automatic retry.') from None
        except ValueError:
            raise WorkerConnectionError('protocol','Worker returned an invalid or rejected response. No automatic retry.') from None
        finally:
            timer.cancel();connection.close()

    def choose(self, kind, model=None, requirements=None):
        ready=[]
        requirements=requirements or {}
        from worker_preflight import matches
        for worker in self.workers:
            try:
                previous=self.store.get('heartbeat',worker['id']) or {}
                if time.time()<previous.get('retry_after',0):continue
                caps=self.request(worker,'/v1/capabilities')
                self.store.put('heartbeat',worker['id'],dict(last_seen=time.time(),failures=0,capabilities=caps))
                if not matches(caps,requirements):continue
                if caps.get('queue',{}).get('blocked_unknown') or caps.get('queue',{}).get('degraded'):continue
                if caps.get('protocol')!=1 or caps.get('durable_jobs') is not True or caps.get('busy') or caps.get('paused'):continue
                if kind=='tests' and caps.get('tests') is not True:continue
                if kind=='inference' and model not in caps.get('models',[]):continue
                installed=caps.get('preflight',{}).get('installed_models')
                if kind=='inference' and installed is not None and model not in installed and model+':latest' not in installed:continue
                host=caps.get('host',{})
                memory=host.get('memory_available_bytes') or 0
                if type(memory) is not int:memory=0
                ready.append((memory,worker))
            except OwnerPaused:
                raise
            except (ValueError,TypeError,AttributeError):
                previous=self.store.get('heartbeat',worker['id']) or {}
                failures=min(8,previous.get('failures',0)+1)
                self.store.put('heartbeat',worker['id'],dict(last_seen=previous.get('last_seen'),
                               failures=failures,retry_after=time.time()+min(300,2**failures)))
                continue
        if not ready:raise ValueError('No registered worker is ready for '+kind)
        return max(ready,key=lambda row:row[0])[1]

    def reconcile(self):
        """Read receipts without replaying work or overwriting newer decisions."""
        from autonomy_store import dispatch_lock, DispatchBusy
        workers={worker['id']:worker for worker in self.workers}
        results=[]
        pending=self.store.pending_dispatches(workers=set(workers))
        for row in sorted(pending,key=lambda row:row.get('updated',0))[:16]:
            worker=workers.get(row['worker'])
            if worker is None:continue
            identifier=row['id']
            expected={key:value for key,value in row.items() if key!='id'}
            try:
                with dispatch_lock(self.state,worker['id']):
                    if self.store.get('dispatch',identifier)!=expected:continue
                    record=dict(expected)
                    try:
                        status=self.request(worker,'/v1/jobs/'+identifier,monitor=True)
                        state=status.get('state')
                        if status.get('job_id')!=identifier:
                            raise ValueError('Mismatched remote receipt')
                        if state not in ('queued','running','done','failed','unknown','not_found'):
                            raise ValueError('Invalid receipt')
                        if state=='done' and not isinstance(status.get('result'),dict):
                            raise ValueError('Missing completed job evidence')
                        record.update(state='unknown' if state=='not_found' else state,updated=time.time())
                        if state=='done':record['result']=status['result']
                    except ValueError:
                        record.update(state='unknown',updated=time.time())
                    if self.store.compare_and_put('dispatch',identifier,expected,record):
                        results.append(dict(job_id=identifier,**record))
            except DispatchBusy:
                continue  # An active submitter owns the authoritative progress.
        return results

    def submit(self,worker,job):
        from autonomy_store import dispatch_lock
        checkpoint(self.state)
        self.reconcile()
        with dispatch_lock(self.state,worker['id']):
            return self._submit_locked(worker,job)

    def _submit_locked(self,worker,job):
        checkpoint(self.state)
        heartbeat=self.store.get('heartbeat',worker['id']) or {}
        caps=heartbeat.get('capabilities',{})
        if caps.get('durable_jobs') is not True:
            caps=self.request(worker,'/v1/capabilities',monitor=True)
        if caps.get('protocol')!=1 or caps.get('durable_jobs') is not True:
            raise ValueError('Update this registered worker to support durable receipts; no job submitted')
        # Unknown work on a selected worker requires explicit owner resolution.
        if self.store.pending_dispatches(limit=1,worker=worker['id']):
            raise ValueError('Worker has unresolved work; reconcile its recorded job ID before dispatch')
        identifier=uuid.uuid4().hex
        from autonomy_store import digest
        record=dict(worker=worker['id'],state='submitting',fingerprint=digest(job),updated=time.time())
        self.store.put('dispatch',identifier,record)
        started=time.monotonic()
        try:
            receipt=self.request(worker,'/v1/jobs',dict(job,job_id=identifier))
            while True:
                state=receipt.get('state')
                if receipt.get('job_id')!=identifier:
                    raise ValueError('Mismatched worker receipt')
                if state not in ('queued','running','done','failed','unknown','not_found'):
                    raise ValueError('Invalid worker job state')
                if state=='done' and not isinstance(receipt.get('result'),dict):
                    raise ValueError('Missing completed job evidence')
                record.update(state='unknown' if state=='not_found' else state,updated=time.time())
                if state=='done':record['result']=receipt['result']
                self.store.put('dispatch',identifier,record)
                if state=='done':
                    return dict(result=receipt['result'],job_id=identifier)
                if state in ('failed','unknown','not_found'):
                    raise ValueError('Remote job '+identifier+' ended '+state+'; no automatic retry')
                checkpoint(self.state)
                if time.monotonic()-started>240:
                    raise ValueError('Remote job deadline exceeded; reconcile '+identifier)
                time.sleep(0.1)
                receipt=self.request(worker,'/v1/jobs/'+identifier,monitor=True)
        except BaseException:
            if record.get('state') not in ('done','failed'):
                record.update(state='unknown',updated=time.time())
                self.store.put('dispatch',identifier,record)
            raise

    def complete(self,model,question,policy,max_tokens=None,recent=None):
        from cluster_history import fallback, validate
        validate(question,policy,recent)
        job=dict(kind='inference',model=model,question=question,policy=policy)
        if max_tokens is not None:
            if type(max_tokens) is not int or not 1<=max_tokens<=4096:
                raise ValueError('Output budget must be between 1 and 4096 tokens')
            job['max_tokens']=max_tokens
        if recent:job['recent']=list(recent)
        worker=self.choose('inference',model,requirements=self.requirements)
        advertised=(self.store.get('heartbeat',worker['id']) or {}).get('capabilities',{}).get('max_output')
        job=clamp_budget(job,advertised)
        if recent:
            heartbeat=self.store.get('heartbeat',worker['id']) or {}
            caps=heartbeat.get('capabilities')
            if isinstance(caps,dict) and caps.get('chat_history') is not True:
                # Older workers ignore unknown fields; retain history as explicitly
                # untrusted context without changing the native path on new workers.
                job['policy']=fallback(policy,recent)
                if len((question+job['policy']).encode('utf8'))>32000:
                    raise ValueError('Inference input exceeds 32 KiB including legacy chat history')
        self.on_event('cluster','Dispatching inference to '+worker['id'],'Selected installed model: '+model)
        data=self.submit(worker,job)
        result=data.get('result')
        if not isinstance(result,dict) or not isinstance(result.get('content'),str):
            raise ValueError('Invalid worker inference result')
        return result['content']


class RemoteTests:
    """Pin one worker for both baseline and candidate comparisons."""
    def __init__(self,cluster):
        self.cluster=cluster
        self.worker=None
        self.requirements={}
        self.image_id=None

    def set_requirements(self,requirements):
        self.requirements=requirements

    def restore_environment(self,identity):
        if not isinstance(identity,dict):return
        if identity.get('worker'):
            self.worker=next((row for row in self.cluster.workers if row.get('id')==identity['worker']),None)
            if self.worker is None:raise ValueError('Previous test worker is no longer registered; start a fresh experiment.')
        if identity.get('image_id'):
            if not re.fullmatch(r'sha256:[a-f0-9]{64}',identity['image_id']):raise ValueError('Previous worker test image identity is invalid.')
            self.image_id=identity['image_id']

    def __call__(self,workspace):
        checkpoint(self.cluster.state)
        if self.worker is None:self.worker=self.cluster.choose('tests',requirements=self.requirements)
        listing=workspace.list_files(limit=201)
        if listing.get('limited') or listing.get('errors') or len(listing['files'])>200:
            raise ValueError('Remote test snapshot exceeds existing runner limits')
        files={name:workspace.read(name) for name in listing['files']}
        from cluster_worker import validate_job
        job=validate_job(dict(kind='tests',files=files),())
        if self.image_id:job['image_id']=self.image_id
        self.cluster.on_event('cluster','Dispatching tests to '+self.worker['id'],'Selected snapshot only; existing isolated runner')
        data=self.cluster.submit(self.worker,job)
        result=data.get('result')
        if not isinstance(result,dict) or type(result.get('status')) is not int or not isinstance(result.get('output'),str):
            raise ValueError('Invalid worker test result')
        environment=result.get('environment',{})
        if self.image_id and environment.get('image_id')!=self.image_id:
            raise ValueError('Worker test environment identity changed')
        self.image_id=environment.get('image_id')
        result['worker']=self.worker['id']
        return result
