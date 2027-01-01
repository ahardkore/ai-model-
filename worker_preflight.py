"""Read-only registered-worker diagnostics and explicit capability constraints."""
import platform
import ssl
import subprocess
import time


def local(root, models=(), certificate=None, backend='ollama'):
    from improvement_planner import host_profile
    from code_runner import available, SOCKET
    host = host_profile(root)
    ready, image = available()
    image_id = None
    if ready:
        try:
            result = subprocess.run(['docker', '--host', SOCKET, 'image', 'inspect', '--format={{.Id}}', image],
                                    capture_output=True, text=True, timeout=5, check=False)
            image_id = result.stdout.strip() if result.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired):
            pass
    expiry = None
    if certificate:
        try:
            expiry = ssl.cert_time_to_seconds(ssl._ssl._test_decode_cert(str(certificate))['notAfter'])
        except (OSError, ValueError, ssl.SSLError):
            pass
    installed=None
    if backend=='native':
        # .grove files are checked when the worker starts; no Ollama is involved.
        installed=list(models)
    elif backend=='lamq' and models:
        try:
            from lamq88 import models as lamq_models
            installed=lamq_models()
        except Exception:
            installed=None
    elif models:
        import http.client
        import json
        connection=http.client.HTTPConnection('127.0.0.1',11434,timeout=2)
        try:
            connection.request('GET','/api/tags')
            response=connection.getresponse()
            raw=response.read(262145)
            if response.status==200 and len(raw)<=262144:
                installed=[row['name'] for row in json.loads(raw).get('models',[]) if isinstance(row.get('name'),str)]
        except (OSError,ValueError,http.client.HTTPException,TypeError,AttributeError):
            pass
        finally:connection.close()
    # LAMQ reports a basename (Gemma-4-...-7.0GB) unless lamq serve was given
    # --model-id, so a full Hugging Face id and its basename both count.
    installed_basenames={row.rsplit('/',1)[-1] for row in installed} if installed else set()
    return dict(architecture=platform.machine(), python=platform.python_version(),
                disk_free_bytes=host['disk_free_bytes'], test_image=image if ready else None,
                test_image_id=image_id, image_ready=bool(image_id), enabled_models=list(models), installed_models=installed,
                models_ready=installed is not None and all(model in installed or model+':latest' in installed or model.rsplit('/',1)[-1] in installed_basenames for model in models),
                certificate_expires=expiry, certificate_seconds_remaining=expiry-time.time() if expiry else None,
                dependencies=['python-stdlib']+(['native-decoder'] if backend=='native' else [])+(['lamq-serve'] if backend=='lamq' else [])+(['docker-test-image'] if image_id else []),
                credentials='authenticated transport checked by coordinator',
                models_note='Read-only local runtime inventory; null means availability could not be checked. No downloads.')


def matches(caps, requirements):
    if not isinstance(requirements, dict):
        raise ValueError('Worker requirements must be an object')
    allowed={'architecture','min_memory_bytes','min_disk_bytes','test_image_id','dependencies'}
    if set(requirements)-allowed:
        raise ValueError('Unknown worker capability requirement')
    preflight=caps.get('preflight', {})
    host=caps.get('host', {})
    if requirements.get('architecture') and preflight.get('architecture')!=requirements['architecture']:
        return False
    for key, actual in [('min_memory_bytes',host.get('memory_available_bytes')),
                        ('min_disk_bytes',preflight.get('disk_free_bytes'))]:
        requested=requirements.get(key,0)
        if type(requested) is not int or requested<0:
            raise ValueError('Resource requirements must be nonnegative integers')
        if requested and (type(actual) is not int or actual<requested):
            return False
    if requirements.get('test_image_id') and requirements['test_image_id']!=preflight.get('test_image_id'):
        return False
    dependencies=requirements.get('dependencies',[])
    if not isinstance(dependencies,list) or not all(isinstance(item,str) for item in dependencies):
        raise ValueError('Dependencies must be a list of capability labels')
    return set(dependencies)<=set(preflight.get('dependencies',[]))


def inspect_cluster(cluster):
    """Explicit inventory only. Never scan, enroll, fix, or disclose credentials."""
    results=[]
    for worker in cluster.workers:
        try:
            caps=cluster.request(worker,'/v1/capabilities',monitor=True)
            results.append(dict(worker=worker['id'], reachable=True, authenticated=True,
                                preflight=caps.get('preflight',{}), host=caps.get('host',{}),
                                models=caps.get('models',[]), tests=caps.get('tests',False)))
        except ValueError as error:
            results.append(dict(worker=worker['id'],reachable=False,category=getattr(error,'code','protocol')))
    return results
