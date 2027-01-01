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
from tempfile import TemporaryDirectory
import threading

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


class Worker:
    def __init__(self, root, models=(), inference=None, tests=None, tests_enabled=True, backend='ollama'):
        self.root=Path(root).resolve()
        self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.models=tuple(models)
        self.slot=threading.Lock()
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
        from cluster_setup import grove_version, payload_status
        preflight=local(self.root,self.models,self.certificate,self.backend)
        tests=self.tests_enabled and ready and preflight['image_ready']
        return dict(protocol=1, host=host_profile(self.root), preflight=preflight, models=list(self.models),
                    chat_history=True, tests=tests, busy=self.slot.locked(),
                    paused=read_control(self.root)['paused'],
                    grove_version=grove_version(), payload=payload_status(),
                    jobs=['tests','inference'] if self.tests_enabled else ['inference'],
                    durable_jobs=True, queue=self.queue.health(), administration=False, runtime=self.backend,
                    max_output=self.max_output)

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
                    if self.backend=='lamq':
                        from lamq88 import complete
                    else:
                        from ollama88 import complete
                    call=complete
                else:
                    call=self.inference
                from cluster_history import native_policy
                recent=job.get('recent',[])
                answer=call(job['model'],job['question'],native_policy(job['policy'],recent),recent,4096,max_tokens=job.get('max_tokens',2048))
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


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bind',default='127.0.0.1')
    parser.add_argument('--port',type=int,default=8091)
    parser.add_argument('--state',type=Path,default=Path('grove-data/worker'))
    parser.add_argument('--token-env',default='GROVE_WORKER_TOKEN')
    parser.add_argument('--model',action='append',default=[],help='Explicit installed model tag; repeatable')
    parser.add_argument('--backend',choices=('ollama','native','lamq'),default='ollama',
                        help='ollama: installed Ollama tags. native: .grove files from --models-dir (Pi Zero W). lamq: models served by a local lamq serve (Apple Silicon/NVIDIA); every --model must match its /v1/models list')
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
    if args.backend=='lamq':
        # The weights stay inside lamq serve (preset-capped streaming or
        # another GPU); this worker only forwards bounded jobs to it, so a
        # low-RAM coordinator can use large models through the cluster.
        import lamq88
        inference=lamq88.complete
        if not models:
            try:
                models=lamq88.models()
            except ValueError as error:
                parser.error('LAMQ workers need at least one --model matching lamq serve, and the server must already be running: '+str(error))
            if not models:
                parser.error('LAMQ workers need at least one --model matching lamq serve /v1/models')
    if args.backend=='native':
        import pi_zero
        from worker_native import NativeInference, resolve, decoder_problem
        if not models:
            parser.error('Native workers need at least one --model .grove tag')
        problem=decoder_problem()
        if problem:
            parser.error(problem)
        pi_zero.configure()
        found=resolve(models,args.models_dir)
        inference=NativeInference(found,idle_seconds=pi_zero.model_idle_seconds())
    # Native (Zero W) workers are inference-only even if --no-tests was not passed.
    worker=Worker(args.state,models,inference=inference,
                  tests_enabled=not args.no_tests and args.backend!='native',backend=args.backend)
    worker.certificate=args.cert
    server=WorkerServer((args.bind,args.port),make_handler(worker,token))
    announcement=None
    try:
        import discovery
        if discovery.should_announce(args.bind):
            announcement=discovery.announce('worker',args.port)
            if announcement is not None:
                print('Grove worker announced via mDNS (_grove._tcp on port %d).'%args.port,flush=True)
    except Exception:
        announcement=None
    if args.cert:
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version=ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(args.cert,args.key)
        server.socket=context.wrap_socket(server.socket,server_side=True)
    try:server.serve_forever()
    finally:
        if announcement is not None:announcement.stop()
        server.server_close()


if __name__=='__main__':main()
