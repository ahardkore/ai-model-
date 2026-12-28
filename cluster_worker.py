"""Explicitly enrolled Grove worker. Fixed isolated-test and local-inference jobs.

No remote shell, package installation, model download, deployment or host-admin
API. TLS is required except on loopback. Configure only on machines you own or
administer. Container isolation does not guarantee host-kernel security.
"""
import argparse
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import ssl
import socket
import sys
from tempfile import TemporaryDirectory
import threading
import time

from autonomy_control import checkpoint, read_control
from code_workspace import CodeWorkspace, MAX_FILE, _parts

MAX_BODY = 3*1024*1024


def validate_job(job, models):
    if not isinstance(job, dict) or job.get('kind') not in ('tests', 'inference'):
        raise ValueError('Unsupported job: only isolated tests and configured model inference are available')
    if job['kind'] == 'tests':
        if 'image_id' in job:
            import re
            if not isinstance(job['image_id'],str) or not re.fullmatch('sha256:[a-f0-9]{64}',job['image_id']):
                raise ValueError('Invalid expected test image identity')
        files = job.get('files')
        if not isinstance(files, dict) or not 1 <= len(files) <= 200:
            raise ValueError('Supply 1–200 selected text files')
        total = 0
        for name, content in files.items():
            _parts(name)
            if not isinstance(content, str):
                raise ValueError('Files must contain text')
            size = len(content.encode('utf8'))
            total += size
            if size > MAX_FILE or total > 2*1024*1024:
                raise ValueError('Test snapshot exceeds existing runner limits')
        names = set(files)
        for name in names:
            parts=name.split('/')
            if any('/'.join(parts[:i]) in names for i in range(1,len(parts))):
                raise ValueError('File/directory conflict')
    else:
        if job.get('model') not in models:
            raise ValueError('Model is not enabled by this worker owner')
        from cluster_history import native_policy, validate
        recent=job.get('recent')
        validate(job.get('question'),native_policy(job.get('policy'),recent),recent)
        if 'max_tokens' in job and (type(job['max_tokens']) is not int or not 1<=job['max_tokens']<=4096):
            raise ValueError('Output budget must be between 1 and 4096 tokens')
    return job


class ReplyStats:
    """Counts and timing of inference replies, kept in memory for this worker run."""

    def __init__(self):
        self.lock = threading.Lock()
        self.ok = 0
        self.failed = 0
        self.last = None

    def record(self, ok, seconds):
        with self.lock:
            if ok:
                self.ok += 1
            else:
                self.failed += 1
            self.last = dict(ok=bool(ok), seconds=round(max(0.0, seconds), 2), at=time.time())

    def snapshot(self):
        with self.lock:
            result = dict(replies_ok=self.ok, replies_failed=self.failed)
            if self.last is not None:
                result.update(last_reply_ok=self.last['ok'], last_reply_seconds=self.last['seconds'],
                              last_reply_at=self.last['at'])
            return result


class Worker:
    def __init__(self, root, models=(), inference=None, tests=None, tests_enabled=True, backend='ollama'):
        self.root=Path(root).resolve()
        self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.models=tuple(models)
        self.slot=threading.Lock()
        self.replies=ReplyStats()
        self.inference=inference
        self.tests=tests
        self.tests_enabled=tests_enabled
        self.backend=backend
        self.max_output=getattr(inference,'max_output',None)
        from worker_queue import WorkerQueue
        self.queue=WorkerQueue(self.root, self.execute)
        self.certificate=None

    def capabilities(self):
        from improvement_planner import host_profile
        from code_runner import available
        ready,_=available()
        from worker_preflight import local
        preflight=local(self.root,self.models,self.certificate,self.backend)
        tests=self.tests_enabled and ready and preflight['image_ready']
        return dict(protocol=1, host=host_profile(self.root), preflight=preflight, models=list(self.models),
                    chat_history=True, tests=tests, busy=self.slot.locked(),
                    paused=read_control(self.root)['paused'],
                    jobs=['tests','inference'] if self.tests_enabled else ['inference'],
                    durable_jobs=True, queue=self.queue.health(), administration=False, runtime=self.backend,
                    max_output=self.max_output, recent_replies=self.replies.snapshot())

    def execute(self, job):
        validate_job(job,self.models)
        checkpoint(self.root)
        if not self.slot.acquire(blocking=False):
            raise ValueError('Worker is busy; no job was started')
        try:
            checkpoint(self.root)
            if job['kind']=='tests' and not self.tests_enabled:
                raise ValueError('Isolated tests are not enabled on this worker')
            if job['kind']=='inference':
                if self.inference is None:
                    from ollama88 import complete
                    call=complete
                else:
                    call=self.inference
                from cluster_history import native_policy
                recent=job.get('recent',[])
                started=time.monotonic()
                try:
                    answer=call(job['model'],job['question'],native_policy(job['policy'],recent),recent,4096,max_tokens=job.get('max_tokens',2048))
                except Exception:
                    self.replies.record(False,time.monotonic()-started)
                    raise
                self.replies.record(True,time.monotonic()-started)
                return dict(content=answer)
            with TemporaryDirectory(prefix='job-',dir=self.root) as folder:
                root=Path(folder)
                for name,text in job['files'].items():
                    target=root/name
                    target.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
                    target.write_text(text,encoding='utf8')
                    target.chmod(0o600)
                workspace=CodeWorkspace(str(root))
                try:
                    checkpoint(self.root)
                    if self.tests is None:
                        from code_runner import run_tests,pin_image
                        image=pin_image()
                        if job.get('image_id',image)!=image:
                            raise ValueError('Owner-configured test image changed; no tests started')
                        return run_tests(workspace,image_id=image)
                    return self.tests(workspace)
                finally:
                    workspace.close()
        finally:
            self.slot.release()


def make_handler(worker, token):
    class Handler(BaseHTTPRequestHandler):
        worker_instance=worker
        def log_message(self,*args):
            pass  # Never log Authorization or submitted source/prompts.

        def setup(self):
            super().setup()
            self.connection.settimeout(15)

        def reply(self, code, data):
            raw=json.dumps(data,allow_nan=False).encode()
            self.send_response(code)
            self.send_header('Content-Type','application/json')
            self.send_header('Content-Length',str(len(raw)))
            self.send_header('Cache-Control','no-store')
            self.end_headers()
            self.wfile.write(raw)

        def authorized(self):
            received=self.headers.get('Authorization','')
            if not hmac.compare_digest(received.encode(), ('Bearer '+token).encode()):
                self.reply(401,dict(error='Worker authentication required'))
                return False
            return True

        def do_GET(self):
            if not self.authorized():return
            if self.path.startswith('/v1/jobs/'):
                try:
                    return self.reply(200,worker.queue.status(self.path[len('/v1/jobs/'):]))
                except ValueError as error:
                    return self.reply(400,dict(error=str(error)))
            if self.path!='/v1/capabilities':return self.reply(404,dict(error='Unknown endpoint'))
            self.reply(200,worker.capabilities())

        def do_POST(self):
            if not self.authorized():return
            if self.path!='/v1/jobs':return self.reply(404,dict(error='Unknown endpoint'))
            try:
                if self.headers.get('Transfer-Encoding') or self.headers.get('Content-Encoding'):
                    raise ValueError('Unsupported request encoding')
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<=MAX_BODY:raise ValueError('Invalid job size')
                raw=self.rfile.read(length)
                if len(raw)!=length:raise ValueError('Incomplete job')
                data=json.loads(raw)
                if isinstance(data,dict) and 'job_id' in data:
                    identifier=data.pop('job_id')
                    validate_job(data,worker.models)
                    checkpoint(worker.root)
                    return self.reply(200,worker.queue.submit(identifier,data))
                result=worker.execute(data)
                self.reply(200,dict(result=result))
            except (ValueError, OSError) as error:
                self.reply(400,dict(error=str(error)))
            except Exception:
                self.reply(500,dict(error='Worker job failed; inspect the worker locally'))
    return Handler


class WorkerServer(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,*args,**kwargs):
        if ':' in args[0][0]:
            self.address_family=socket.AF_INET6
        self.connections=threading.BoundedSemaphore(8)
        super().__init__(*args,**kwargs)

    def server_close(self):
        super().server_close()
        if hasattr(self.RequestHandlerClass,'worker_instance'):
            self.RequestHandlerClass.worker_instance.queue.close()

    def process_request(self,request,address):
        if not self.connections.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request,address)
        except BaseException:
            self.connections.release()
            raise

    def process_request_thread(self,*args):
        try:super().process_request_thread(*args)
        finally:self.connections.release()


# Exit status for a configuration problem (EX_CONFIG). Services list it in
# RestartPreventExitStatus, so a board that cannot work is stopped and reported
# instead of being restarted forever.
EXIT_CONFIG=78


def config_failure(message):
    print('grove-worker: '+message,file=sys.stderr,flush=True)
    sys.exit(EXIT_CONFIG)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bind',default='127.0.0.1')
    parser.add_argument('--port',type=int,default=8091)
    parser.add_argument('--state',type=Path,default=Path('grove-data/worker'))
    parser.add_argument('--token-env',default='GROVE_WORKER_TOKEN')
    parser.add_argument('--model',action='append',default=[],help='Explicit installed model tag; repeatable')
    parser.add_argument('--backend',choices=('ollama','native'),default='ollama',
                        help='ollama: installed Ollama tags. native: .grove files from --models-dir (Pi Zero W)')
    parser.add_argument('--models-dir',type=Path,default=Path('models'),help='Folder holding .grove files for --backend native')
    parser.add_argument('--no-tests',action='store_true',help='Advertise and run inference only; refuse test jobs')
    parser.add_argument('--cert',type=Path)
    parser.add_argument('--key',type=Path)
    args=parser.parse_args()
    token=os.environ.get(args.token_env,'')
    if len(token)<32 or not token.isascii() or any(c.isspace() for c in token):
        parser.error('Set a private random ASCII worker token of at least 32 characters in the named environment variable')
    if bool(args.cert)!=bool(args.key):parser.error('Supply both --cert and --key')
    if args.bind not in ('127.0.0.1','::1','localhost') and not args.cert:
        parser.error('Non-loopback worker listeners require TLS --cert and --key')
    from cpu_policy import configure_cpu_threads, lower_background_priority
    configure_cpu_threads();lower_background_priority()
    inference=None;models=args.model
    if args.backend=='native':
        import pi_zero
        from worker_native import NativeInference, resolve, decoder_problem
        if not models:
            config_failure('native workers need at least one --model .grove tag')
        problem=decoder_problem()
        if problem:
            config_failure(problem)
        pi_zero.configure()
        try:
            found=resolve(models,args.models_dir)
        except ValueError as error:
            config_failure(str(error))
        inference=NativeInference(found,idle_seconds=pi_zero.model_idle_seconds())
    # Native (Zero W) workers are inference-only even if --no-tests was not passed.
    worker=Worker(args.state,models,inference=inference,
                  tests_enabled=not args.no_tests and args.backend!='native',backend=args.backend)
    worker.certificate=args.cert
    server=WorkerServer((args.bind,args.port),make_handler(worker,token))
    if args.cert:
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version=ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(args.cert,args.key)
        server.socket=context.wrap_socket(server.socket,server_side=True)
    try:server.serve_forever()
    finally:server.server_close()


if __name__=='__main__':main()
