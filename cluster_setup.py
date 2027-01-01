"""Owner-run worker setup and private enrollment import. No remote shell/scanning.

Run worker setup on each chosen machine, then securely copy its private join
file to the coordinator. Secrets are written to private files, never printed.
"""
import argparse
import base64
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import shlex
from io import BytesIO
import socket
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile

HERE=Path(__file__).resolve().parent
WORKER_FILES=('file_locks.py','cluster_setup.py','cluster_worker.py','cluster_history.py','autonomy_control.py',
              'code_workspace.py','code_runner.py','improvement_planner.py',
              'cpu_policy.py','low_power.py','pi_zero.py','ollama88.py','hailo_hat.py','lamq88.py',
              'discovery.py','worker_queue.py','autonomy_store.py',
              'idle_autonomy.py','inbox.py','self_state.py','intrinsic_goals.py','consolidation.py','self_repair.py','subconscious.py','self_maintenance_skills.py','host_actions.py','drives.py','autonomy_settings.py','worker_preflight.py','worker_monitor.py','autonomy_admin.py',
              'worker.py','worker_native.py','dialogue.py','VERSION')
DECODER=('grove.exe' if os.name=='nt' else 'grove')


def grove_version(directory=None):
    """Installed Grove version next to the worker files, or 'unknown'."""
    try:
        text=((Path(directory)/'VERSION') if directory else HERE/'VERSION').read_text(encoding='utf8').strip()
    except (OSError,ValueError):
        return 'unknown'
    return text[:40] if text else 'unknown'


def payload_status(directory=None):
    """Which worker payload files exist in a Grove folder (bounded names).

    A partial or stale folder (e.g. cluster_setup.py updated without the
    newer payload files) otherwise fails downloads with an opaque dropped
    connection; naming the missing files turns it into a fixable message.
    """
    base=Path(directory) if directory else HERE
    missing=[name for name in WORKER_FILES if not (base/name).is_file()]
    return dict(complete=not missing,missing=missing[:10],total=len(WORKER_FILES))


def private_json(path,data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    private_text(path,json.dumps(data,indent=2)+'\n')


def private_text(path,text):
    path=Path(path)
    fd,name=tempfile.mkstemp(dir=path.parent,prefix='.cluster-')
    try:
        with os.fdopen(fd,'w',encoding='utf8',newline='') as stream:
            stream.write(text);stream.flush();os.fsync(stream.fileno())
        os.replace(name,path)
    finally:Path(name).unlink(missing_ok=True)


def identifier(value):
    if not isinstance(value,str) or not re.fullmatch(r'[a-z][a-z0-9-]{0,31}',value):
        raise ValueError('Use a worker id of lowercase letters, digits or hyphens, starting with a letter (max 32)')
    return value


def hostname(value):
    try:
        return 'IP:'+str(ipaddress.ip_address(value))
    except ValueError:
        if (not isinstance(value,str) or len(value)>253 or
                not all(re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?',part) for part in value.split('.'))):
            raise ValueError('Supply this worker’s reachable DNS name or IP address') from None
        return 'DNS:'+value


def quote(value):
    if any(c in str(value) for c in '\n\r\x00'):
        raise ValueError('Invalid service argument')
    return '"'+str(value).replace('\\','\\\\').replace('"','\\"').replace('%','%%').replace('$','$$')+'"'


def _bare_path(value):
    """Write a path bare for WorkingDirectory=/EnvironmentFile= assignments.

    systemd strips quotes on ExecStart tokens but not on path settings:
    a quoted WorkingDirectory is taken literally and rejected as
    "path is not absolute". Percent signs are escaped for specifier
    expansion; paths with whitespace are not supported (Pi homes have none).
    """
    text = str(value)
    if any(c in text for c in '\n\r\x00'):
        raise ValueError('Invalid service path')
    return text.replace('%', '%%')


def check_native_speed(tag, directory=HERE, accept_slow=False, measure=None):
    """Decoder check and speed estimate for a native worker. Raises if it cannot work.

    A board whose full reply would exceed the worker's time limit is useless as a
    worker, so it is refused unless the owner explicitly accepts it.
    """
    from worker_native import resolve, self_test, speed_verdict, DECODER_TIMEOUT, MAX_OUTPUT
    resolve([tag],Path(directory)/'models')
    try:
        seconds=(measure or self_test)(Path(directory)/'models'/(tag+'.grove'))
    except Exception as error:
        raise ValueError('the decoder check failed ('+type(error).__name__+'); run install-zero-w.sh again') from None
    band,full=speed_verdict(seconds)
    print('Decoder check passed: 8 characters in %.1f s.' % seconds)
    if band=='fast':
        print('Estimate: a full %d-character reply takes about %d s. Good for this worker.' % (MAX_OUTPUT,full))
    elif band=='slow':
        print('Estimate: a full %d-character reply takes about %d s (limit %d s). Usable, but slow.' % (MAX_OUTPUT,full,DECODER_TIMEOUT))
    else:
        print('Estimate: a full %d-character reply takes about %d s, over the %d s limit.' % (MAX_OUTPUT,full,DECODER_TIMEOUT))
        if not accept_slow:
            raise ValueError('this board would time out on full replies; choose a smaller model, or pass --accept-slow to enrol it anyway')
    return band


def native_problem(directory=HERE):
    """Explain what a native (Pi Zero W) worker still needs, or return ''."""
    directory=Path(directory)
    if not (directory/DECODER).is_file():
        return ('The native decoder is not built in this folder. On a Pi Zero W run: sh install-zero-w.sh '
                '(it builds the decoder and installs the models), then run this setup again.')
    from worker_native import available
    if not available(directory/'models'):
        return 'No small .grove model fits this board in models/. Run sh install-zero-w.sh first.'
    return ''


def setup_worker(worker_id,host,port,home,models=(),image='',enable=True,backend='ollama',models_dir=None):
    identifier(worker_id);san=hostname(host)
    if type(port) is not int or not 1<=port<=65535:raise ValueError('Use a port from 1 to 65535')
    if not shutil.which('openssl'):raise ValueError('Install your host’s OpenSSL package before setup')
    if any(not isinstance(model,str) or not model.strip() or len(model)>200 for model in models):
        raise ValueError('Use installed model tags up to 200 characters')
    if image and not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._/:@-]{0,255}',image):
        raise ValueError('Use a trusted preinstalled Docker image tag')
    if backend not in ('ollama','native','lamq'):raise ValueError('Backend must be ollama, native or lamq')
    if backend=='lamq':
        # LAMQ workers forward to a lamq serve that must already be running here;
        # check its /v1/models before writing any identity (like the native check).
        try:
            from lamq88 import models as lamq_models
            served=lamq_models()
        except Exception:
            raise ValueError('Start lamq serve on this machine first (for example: lamq serve <model> --preset auto), then run setup again')
        served_basenames={row.rsplit('/',1)[-1] for row in served}
        if models and not all(model in served or model.rsplit('/',1)[-1] in served_basenames for model in models):
            raise ValueError('Every --model must match lamq serve /v1/models '+str(served)+' (or its basename)')
    if backend=='native':
        # Native workers serve inference only, from .grove files; check before writing any identity.
        if image:raise ValueError('Native workers run inference only; leave out the Docker test image')
        from worker_native import resolve
        models_dir=Path(models_dir) if models_dir else HERE/'models'
        resolve(list(models),models_dir)
    base=Path(home)/'.config/grove/workers'/worker_id
    base.mkdir(parents=True,exist_ok=True,mode=0o700);base.chmod(0o700)
    lock=base/'setup.lock'
    import file_locks as fcntl
    with lock.open('a') as stream:
        fcntl.flock(stream,fcntl.LOCK_EX)
        token_file=base/'worker.env';cert=base/'worker-cert.pem';key=base/'worker-key.pem'
        join=base/'join.json'
        if join.exists():
            existing=json.loads(join.read_text())
            expected='https://'+('['+host+']' if ':' in host else host)+':'+str(port)
            if existing.get('url')!=expected:
                raise ValueError('Existing identity has another address; use a new worker id or explicitly retire the old identity')
            if not token_file.exists() or not cert.exists() or not key.exists():
                raise ValueError('Existing setup is incomplete; inspect it locally instead of silently rotating credentials')
            token=existing['token']
        else:
            if any(path.exists() for path in (token_file,cert,key)):
                raise ValueError('Partial identity exists; inspect it locally before retrying')
            # Standard TLS certificate generation, not a custom crypto protocol.
            with tempfile.TemporaryDirectory(dir=base) as temporary:
                stage=Path(temporary)
                subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-sha256','-nodes',
                                '-days','365','-subj','/CN='+host,'-addext','subjectAltName='+san,
                                '-keyout',str(stage/'key.pem'),'-out',str(stage/'cert.pem')],
                               check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=60)
                private_text(key,(stage/'key.pem').read_text())
                private_text(cert,(stage/'cert.pem').read_text())
            token=secrets.token_urlsafe(48)
        private_text(token_file,'GROVE_WORKER_TOKEN='+token+'\nGROVE_CODE_TEST_IMAGE='+image+'\n')
        url='https://'+('['+host+']' if ':' in host else host)+':'+str(port)
        private_json(join,dict(version=1,id=worker_id,url=url,token=token,certificate=cert.read_text(),models=list(models),test_image_configured=bool(image)))
        directory=Path(home)/'.config/systemd/user';directory.mkdir(parents=True,exist_ok=True)
        args=[sys.executable,str(HERE/'cluster_worker.py'),'--bind','::' if san.startswith('IP:') and ':' in host else '0.0.0.0','--port',str(port),
              '--state',str(base/'state'),'--cert',str(cert),'--key',str(key)]
        for model in models:args.extend(['--model',model])
        extra=''
        if backend=='native':
            args.extend(['--backend','native','--models-dir',str(models_dir),'--no-tests'])
            # Same caps as the Zero W dashboard, so the board's SSH and SD card keep headroom.
            extra='Environment="GROVE_PROFILE=zero"\nMemoryHigh=320M\nMemoryMax=384M\n'
        if backend=='lamq':
            args.extend(['--backend','lamq'])
        service=('[Unit]\nDescription=Grove enrolled worker '+worker_id+'\n'
                 '[Service]\nType=simple\nUMask=0077\nNice=10\n'
                 'WorkingDirectory='+_bare_path(HERE)+'\nEnvironmentFile='+_bare_path(token_file)+'\n'+extra+
                 'ExecStart='+' '.join(quote(value) for value in args)+'\n'
                 'Restart=on-failure\nRestartSec=10\n[Install]\nWantedBy=default.target\n')
        unit='grove-worker-'+worker_id+'.service'
        private_text(directory/unit,service)
        if enable:
            try:
                subprocess.run(['systemctl','--user','daemon-reload'],check=True,capture_output=True,timeout=60)
                subprocess.run(['systemctl','--user','enable','--now',unit],check=True,capture_output=True,timeout=60)
            except (OSError,subprocess.SubprocessError):
                raise ValueError('the systemd user session is not available. Log in over SSH as the Grove user '
                                 '(or run: sudo loginctl enable-linger <user>), then run this setup again') from None
        return join


LOCAL_UNIT='grove.service'
WORKER_PREFIX='grove-worker-'


def installed_worker_ids(unit_dir):
    """Worker ids that have a service unit on this board."""
    names=sorted(path.name for path in Path(unit_dir).glob(WORKER_PREFIX+'*.service'))
    return [name[len(WORKER_PREFIX):-len('.service')] for name in names]


def mode_plan(mode, unit_dir, worker_id=None):
    """The ordered systemctl steps that switch this board, without running them.

    Worker mode stops the local dashboard before it starts the worker, so the two
    never share the board's 512 MB. Local mode does the reverse. Each side is also
    disabled or enabled, so the chosen mode survives a reboot.
    """
    unit_dir=Path(unit_dir)
    ids=installed_worker_ids(unit_dir)
    if mode=='worker':
        if worker_id is None:
            if len(ids)!=1:
                raise ValueError('Choose --id: this board has '+str(len(ids))+' workers' if ids else
                                 'No worker is set up on this board; run cluster_setup.py worker first.')
            worker_id=ids[0]
        worker=WORKER_PREFIX+worker_id+'.service'
        if not (unit_dir/worker).is_file():
            raise ValueError('Worker '+worker_id+' is not set up on this board.')
        return [('stop',LOCAL_UNIT),('disable',LOCAL_UNIT),('enable',worker),('start',worker)]
    if mode=='local':
        if not (unit_dir/LOCAL_UNIT).is_file():
            raise ValueError('The local dashboard is not installed; run sh install-zero-w.sh first.')
        workers=[WORKER_PREFIX+name+'.service' for name in ids]
        return ([('stop',worker) for worker in workers]+[('disable',worker) for worker in workers]+
                [('enable',LOCAL_UNIT),('start',LOCAL_UNIT)])
    raise ValueError('Mode must be worker or local')


def unit_states(unit_dir, run=subprocess.run):
    """Read-only: is each unit running, and will it start at boot?"""
    names=[LOCAL_UNIT]+[WORKER_PREFIX+name+'.service' for name in installed_worker_ids(unit_dir)]
    states={}
    for name in names:
        active=run(['systemctl','--user','is-active',name],capture_output=True,text=True,timeout=30).stdout.strip()
        enabled=run(['systemctl','--user','is-enabled',name],capture_output=True,text=True,timeout=30).stdout.strip()
        states[name]=dict(active=active or 'unknown',enabled=enabled or 'unknown')
    return states


def switch_mode(mode, unit_dir, worker_id=None, dry_run=False, run=subprocess.run, say=print):
    steps=mode_plan(mode,unit_dir,worker_id)
    for action,unit in steps:
        if dry_run:
            say('plan: systemctl --user '+action+' '+unit)
            continue
        result=run(['systemctl','--user',action,unit],capture_output=True,text=True,timeout=120)
        if result.returncode!=0:
            # systemctl's message names the unit and the problem; it never contains credentials.
            raise ValueError('systemctl '+action+' '+unit+' failed; see systemctl --user status '+unit)
        say('  '+action+' '+unit)
    if not dry_run:
        say('Board is now in '+mode+' mode. Check with: cluster_setup.py mode')


def import_worker(join_file,inventory,home):
    from cluster_client import load_inventory
    with Path(join_file).open('rb') as stream:raw=stream.read(16385)
    if len(raw)>16384:raise ValueError('Enrollment file too large')
    data=json.loads(raw)
    if not isinstance(data,dict) or data.get('version')!=1:raise ValueError('Unsupported enrollment file')
    worker_id=identifier(data.get('id'))
    token=data.get('token','')
    if (not isinstance(token,str) or not re.fullmatch(r'[A-Za-z0-9_-]{32,128}',token)):
        raise ValueError('Invalid enrollment credential')
    certificate=data.get('certificate','')
    import ssl
    if not isinstance(certificate,str) or len(certificate)>8192:
        raise ValueError('Invalid worker certificate')
    try:ssl.create_default_context(cadata=certificate)
    except (ssl.SSLError,ValueError):raise ValueError('Invalid worker certificate') from None
    directory=Path(home)/'.config/grove';directory.mkdir(parents=True,exist_ok=True,mode=0o700)
    inventory=Path(inventory).resolve();inventory.parent.mkdir(parents=True,exist_ok=True)
    # Protect the inventory, credentials and CA update as one owner operation.
    import file_locks as fcntl
    with (directory/'enrollment.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        workers=load_inventory(inventory) if inventory.exists() else []
        envname='GROVE_WORKER_TOKEN_'+worker_id.upper().replace('-','_')
        ca=directory/('worker-'+worker_id+'-ca.pem')
        row=dict(id=worker_id,url=data.get('url'),token_env=envname,ca_file=str(ca),test_image_configured=data.get('test_image_configured') is True)
        matches=[value for value in workers if value['id']==worker_id]
        if matches and matches[0]!=row:
            raise ValueError('Worker id already registered with different settings; retire it explicitly before replacement')
        envfile=directory/'cluster.env'
        lines=envfile.read_text().splitlines() if envfile.exists() else []
        current=next((line.split('=',1)[1] for line in lines if line.startswith(envname+'=')),None)
        if current is not None and current!=token:raise ValueError('Credential differs from existing enrollment; explicit rotation is required')
        if ca.exists() and ca.read_text()!=certificate:raise ValueError('Certificate differs from existing enrollment; explicit rotation is required')
        updated=workers if matches else workers+[row]
        # Validate the complete inventory before writing any credentials.
        with tempfile.TemporaryDirectory() as temporary:
            check=Path(temporary)/'inventory.json';check.write_text(json.dumps({'workers':updated}))
            load_inventory(check)
        private_text(ca,certificate)
        if current is None:lines.append(envname+'='+token)
        private_text(envfile,'\n'.join(lines)+'\n')
        private_json(inventory,dict(workers=updated))
    return worker_id


def configure_plan(path, inventory, model=None, remote_tests=False):
    path=Path(path)
    data=json.loads(path.read_text())
    if not isinstance(data,dict) or not isinstance(data.get('tasks'),list):
        raise ValueError('Use an existing improvement plan')
    if model is not None and (not isinstance(model,str) or not model.strip() or len(model)>200):
        raise ValueError('Supply an installed worker model tag')
    current=data.get('cluster',{})
    if not isinstance(current,dict):raise ValueError('Invalid existing cluster settings')
    current=dict(current,inventory=str(Path(inventory).resolve()))
    if model is not None:current['model']=model
    if remote_tests:current['tests']=True
    data['cluster']=current
    private_json(path,data)


def bundle(path):
    path=Path(path)
    # Exclusive creation: never overwrite an owner's existing file.
    with path.open('xb') as stream, zipfile.ZipFile(stream,'w',zipfile.ZIP_DEFLATED) as archive:
        for name in WORKER_FILES:archive.write(HERE/name,name)


def _guided_options(options):
    """Validate dashboard worker options and return the normalized choices."""
    if not isinstance(options,dict):raise ValueError('Invalid worker setup options')
    worker_id=identifier(options.get('id'))
    host=hostname(options.get('host'))
    host_arg=options['host'].strip()
    port=options.get('port',8091)
    if type(port) is not int or not 1<=port<=65535:raise ValueError('Use a port from 1 to 65535')
    backend=options.get('backend','ollama')
    if backend not in ('ollama','native','lamq'):raise ValueError('Backend must be ollama, native or lamq')
    model=options.get('model','')
    if model and (not isinstance(model,str) or not model.strip() or len(model)>200):
        raise ValueError('Use an installed model tag up to 200 characters')
    image=options.get('test_image','')
    if image and not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._/:@-]{0,255}',image):
        raise ValueError('Use a trusted preinstalled Docker image tag')
    if backend=='native':
        # Native workers serve inference only; setup_worker checks the same, so fail early.
        if image:raise ValueError('Native workers run inference only; leave out the Docker test image')
        if not model:raise ValueError('Choose the preinstalled native .grove model tag for this worker')
    start=options.get('start',True)
    if type(start) is not bool:raise ValueError('Invalid service start option')
    return dict(id=worker_id,host=host,host_arg=host_arg,port=port,backend=backend,
                model=model.strip(),image=image,start=start)


def worker_launcher(options):
    """The setup-worker.sh contents for normalized options (runs the documented CLI)."""
    o=options if isinstance(options.get('host'),str) and options['host'].startswith(('IP:','DNS:')) else _guided_options(options)
    args=['python3','cluster_setup.py','worker','--id',o['id'],'--host',o['host_arg'],
          '--port',str(o['port']),'--backend',o['backend']]
    if o['model']:args.extend(['--model',o['model']])
    if o['image']:args.extend(['--test-image',o['image']])
    if not o['start']:args.append('--prepare-only')
    return ('#!/bin/sh\n'
            '# Generated by Grove. Downloads and installs nothing; review before running.\n'
            'set -eu\n'
            'cd "$(dirname "$0")"\n'
            'exec '+shlex.join(args)+' "$@"\n')


def guided_installer(options):
    """Self-extracting worker setup: one command on the Pi, no Python shown.

    The returned shell script embeds a compressed archive of WORKER_FILES plus a
    generated setup-worker.sh. Running it copies the files into
    ~/grove-worker-<id> and runs setup with the owner's chosen options. It embeds
    no token, certificate or coordinator secret; enrollment remains explicit.
    """
    o=_guided_options(options)
    launcher=worker_launcher(o).encode()
    readme=('Grove worker setup for '+o['id']+' ('+o['host_arg']+':'+str(o['port'])+')\n\n'
        'This folder was created by the grove-worker-'+o['id']+'.sh setup file.\n'
        'To run setup again, use: sh setup-worker.sh\n'
        'To write private identity files without starting the service yet, use:\n'
        '    sh setup-worker.sh --prepare-only\n\n'
        'Prerequisites: Python 3.10+, OpenSSL with req -addext, and a systemd user\n'
        'session. Test jobs also need Docker and a trusted preinstalled Python test\n'
        'image; inference needs Ollama and the selected model. Setup downloads and\n'
        'installs nothing and stores no credentials in this folder.\n\n'
        'When setup finishes it prints the private join.json path. Transfer that file\n'
        'securely to the main Grove and select it in Activity → Add a machine, or paste\n'
        'its contents into that form on your own local Grove. Never paste it into chat.\n')
    payload=BytesIO()
    with tarfile.open(fileobj=payload,mode='w:gz') as archive:
        for name in WORKER_FILES:archive.add(HERE/name,name)
        info=tarfile.TarInfo('setup-worker.sh');info.size=len(launcher);info.mode=0o755
        archive.addfile(info,BytesIO(launcher))
        raw=readme.encode();info=tarfile.TarInfo('START-HERE.txt');info.size=len(raw);info.mode=0o644
        archive.addfile(info,BytesIO(raw))
    encoded=base64.b64encode(payload.getvalue()).decode('ascii')
    script=('#!/bin/sh\n'
            '# Generated by Grove for worker '+o['id']+' ('+o['host_arg']+':'+str(o['port'])+').\n'
            '# Copies the worker files into ~/grove-worker-'+o['id']+' and runs setup.\n'
            '# Downloads and installs nothing; review before running.\n'
            'set -eu\n'
            'target="$HOME/grove-worker-'+o['id']+'"\n'
            'tmp=$(mktemp)\n'
            'sed -n \'/^__GROVE_PAYLOAD_BELOW__$/,$p\' "$0" | tail -n +2 | base64 -d > "$tmp"\n'
            'mkdir -p "$target"\n'
            'tar xzf "$tmp" -C "$target"\n'
            'rm -f "$tmp"\n'
            'cd "$target"\n'
            'exec sh setup-worker.sh "$@"\n'
            '__GROVE_PAYLOAD_BELOW__\n'+encoded+'\n')
    return script.encode('utf8')


def prompt(label, default=''):
    answer=input(label+(' ['+default+']' if default else '')+': ').strip()
    return answer or default


def wizard():
    print('Grove cluster setup — runs only on machines you choose.')
    role=prompt('Set up this machine as a worker, or import a join file? (worker/join)', 'worker')
    if role=='worker':
        import pi_zero
        zero=pi_zero.is_zero_w()
        if zero:
            problem=native_problem()
            if problem:
                print(problem);return
        default=re.sub('[^a-z0-9-]', '-', socket.gethostname().lower()).strip('-')[:28]
        if not default or not default[0].isalpha():default='grove-worker'
        name=prompt('Worker name',default)
        host=prompt('DNS name or IP reachable from the main Grove',socket.gethostname())
        if zero:
            from worker_native import available, default_tag
            print('Raspberry Pi Zero W detected: this board will serve small native .grove models.')
            print('No Docker or Ollama is needed, and inference only (no tests).')
            model=prompt('Native model to serve', default_tag(available(HERE/'models')))
            if model:
                from worker_native import resolve, self_test
                try:
                    resolve([model],HERE/'models')
                    print('Checking the decoder on this board (this can take a little while)...')
                    seconds=self_test(HERE/'models'/(model+'.grove'))
                except Exception as error:
                    print('The decoder check failed ('+type(error).__name__+'). Nothing was changed.')
                    print('Run sh install-zero-w.sh again, then rerun this setup.')
                    return
                print('Decoder check passed: 8 characters in %.1f s.' % seconds)
                from worker_native import speed_verdict, DECODER_TIMEOUT, MAX_OUTPUT
                band,full=speed_verdict(seconds)
                if band=='fast':
                    print('Estimate: a full %d-character reply takes about %d s. Good for this worker.' % (MAX_OUTPUT,full))
                elif band=='slow':
                    print('Estimate: a full %d-character reply takes about %d s (limit %d s). Usable, but slow.' % (MAX_OUTPUT,full,DECODER_TIMEOUT))
                else:
                    print('Estimate: a full %d-character reply takes about %d s, over the %d s limit.' % (MAX_OUTPUT,full,DECODER_TIMEOUT))
                    print('This board would time out on full replies, so it would be of little use as a worker.')
                    if prompt('Enrol it anyway? (yes/no)','no').lower()!='yes':
                        print('Cancelled. Nothing was changed. Try a smaller model, or a faster board.');return
            image=''
            backend='native'
        else:
            model=prompt('Installed Ollama model tag (leave empty for no inference)')
            image=prompt('Trusted installed Docker test image (leave empty for no tests)')
            backend='ollama'
        print('This creates a TLS identity/private credentials and enables a user worker service.')
        print('It does not install Docker, Ollama, models or packages.')
        if prompt('Proceed on this machine? (yes/no)','no').lower()!='yes':
            print('Cancelled. Nothing was changed.');return
        path=setup_worker(name,host,8091,Path.home(),[model] if model else [],image,backend=backend)
        print('Worker setup requested. On the main Grove, open Activity → Add worker and select this private file:')
        print(path)
        print('Transfer it securely; do not paste its contents into chat. Check the worker service locally for startup errors.')
    elif role=='join':
        path=Path(prompt('Private enrollment file path')).expanduser()
        inventory=HERE/'cluster.json'
        name=import_worker(path,inventory,Path.home())
        print('Registered '+name+'. No job was started. Use Activity to configure remote work, or the documented join options.')
    else:raise ValueError('Choose worker or join')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest='command',required=True)
    worker=commands.add_parser('worker',help='Run on a chosen worker host')
    worker.add_argument('--id',required=True);worker.add_argument('--host',required=True)
    worker.add_argument('--port',type=int,default=8091)
    worker.add_argument('--model',action='append',default=[])
    worker.add_argument('--test-image',default='')
    worker.add_argument('--backend',choices=('ollama','native','lamq'),default=None,
                        help='native serves .grove files from models/ (default on a Pi Zero W); lamq forwards to a running lamq serve on this machine')
    worker.add_argument('--accept-slow',action='store_true',
                        help='enrol even if a full reply would exceed the time limit')
    worker.add_argument('--prepare-only',action='store_true',help='Write private identity/service files without enabling the service')
    enroll=commands.add_parser('join',help='Import a private enrollment file on the coordinator')
    enroll.add_argument('file',type=Path);enroll.add_argument('--inventory',type=Path,default=HERE/'cluster.json')
    enroll.add_argument('--configure',type=Path,help='Also configure this existing improvement plan')
    enroll.add_argument('--model',help='Installed worker model tag for that plan')
    enroll.add_argument('--tests',action='store_true',help='Use registered workers for plan tests')
    commands.add_parser('doctor',help='Read-only prerequisite check; installs nothing')
    switch=commands.add_parser('mode',help='Switch this board between worker and local Grove (or show which is active)')
    switch.add_argument('choice',nargs='?',choices=('worker','local'),help='worker: serve the cluster. local: run your own Grove.')
    switch.add_argument('--id',dest='worker_id',help='Worker id, if this board has more than one')
    switch.add_argument('--dry-run',action='store_true',help='Print the systemctl steps; change nothing')
    pack=commands.add_parser('bundle',help='Create a small credential-free worker source archive')
    pack.add_argument('file',type=Path)
    if len(sys.argv)==1:
        try:
            if not sys.stdin.isatty():
                parser.error('Run interactively for guided setup, or use --help for explicit commands')
            wizard()
        except (EOFError,KeyboardInterrupt):
            print('\nSetup cancelled. Existing files, if created, were retained for inspection.')
        except (ValueError,OSError,subprocess.SubprocessError):
            parser.exit(1,'Setup could not complete. Inspect local prerequisites or run cluster_setup.py doctor.\n')
        return
    args=parser.parse_args()
    try:
        if args.command=='doctor':
            import pi_zero
            from worker_native import available
            print(json.dumps(dict(python=sys.version.split()[0], openssl=bool(shutil.which('openssl')),
                                  systemctl=bool(shutil.which('systemctl')), docker=bool(shutil.which('docker')),
                                  zero_w=pi_zero.is_zero_w(), native_decoder=(HERE/DECODER).is_file(),
                                  native_models=available(HERE/'models'),
                                  note='Presence only, not service/model/image readiness. Nothing was installed.'),indent=2))
        elif args.command=='worker':
            import pi_zero
            backend=args.backend or ('native' if pi_zero.is_zero_w() else 'ollama')
            models=list(args.model)
            if backend=='native':
                from worker_native import available, default_tag
                problem=native_problem()
                if problem:raise ValueError(problem)
                if not models:models=[default_tag(available(HERE/'models'))]
                check_native_speed(models[0],HERE,args.accept_slow)
            path=setup_worker(args.id,args.host,args.port,Path.home(),models,args.test_image,not args.prepare_only,
                              backend=backend)
            print('Worker identity prepared. Private enrollment file: '+str(path))
            print('Transfer this file securely to the coordinator; do not paste its contents into chat or commit it.')
            print('Service activation was '+('skipped.' if args.prepare_only else 'requested; inspect systemctl --user status grove-worker-'+args.id+'.service'))
        elif args.command=='mode':
            unit_dir=Path.home()/'.config/systemd/user'
            if args.choice is None:
                print(json.dumps(unit_states(unit_dir),indent=2))
            else:
                switch_mode(args.choice,unit_dir,args.worker_id,args.dry_run)
        elif args.command=='join':
            if (args.model or args.tests) and not args.configure:
                raise ValueError('--model and --tests require --configure')
            worker_id=import_worker(args.file,args.inventory,Path.home())
            if args.configure:
                configure_plan(args.configure,args.inventory,args.model,args.tests)
            print('Registered worker '+worker_id+'. Credentials were saved privately; no remote job was run.')
            print('Coordinator runs and daily services can use the private ~/.config/grove/cluster.env credentials. The daily timer is not enabled by joining.')
        else:
            bundle(args.file);print('Created credential-free worker bundle: '+str(args.file))
    except (ValueError,OSError,subprocess.SubprocessError) as error:
        # Enrollment parsing failures must never echo certificate/token content.
        reason=str(error) if type(error) is ValueError else type(error).__name__+'; inspect local prerequisites and permissions'
        parser.exit(1,'Setup failed: '+reason.rstrip('.')+'. No secrets were printed.\n')


if __name__=='__main__':main()
