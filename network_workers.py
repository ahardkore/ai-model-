"""Owner-triggered private IPv4 discovery and registered-worker diagnostics.

Discovery is one TCP connect per address/selected port, with no credentials,
service identification, enrollment, shell commands or automatic job dispatch.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import ipaddress
from pathlib import Path
import socket
import threading

_gate=threading.BoundedSemaphore(1)
PRIVATE=[ipaddress.ip_network(value) for value in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16','127.0.0.0/8')]


def scope(cidr,port):
    if not isinstance(cidr,str):raise ValueError('Specify a private IPv4 CIDR range you administer')
    try:network=ipaddress.ip_network(cidr.strip(),strict=True)
    except ValueError:raise ValueError('Use a network CIDR such as 192.168.1.0/24') from None
    if network.version!=4 or network.num_addresses>256 or not any(network.subnet_of(parent) for parent in PRIVATE):
        raise ValueError('Scan at most 256 addresses inside a private IPv4 or loopback range')
    if type(port) is not int or not 1<=port<=65535:raise ValueError('Choose one TCP port from 1 to 65535')
    return network


def scan(cidr,port=8091):
    network=scope(cidr,port)
    if not _gate.acquire(blocking=False):raise ValueError('A network check is already running')
    try:
        addresses=[str(host) for host in network.hosts()]
        def probe(address):
            try:
                with socket.create_connection((address,port),timeout=0.4):
                    return dict(address=address,port=port,state='open',
                                message='TCP port accepts connections. Service identity is unverified; enroll separately.')
            except OSError:return None
        with ThreadPoolExecutor(max_workers=16) as pool:
            found=[row for row in pool.map(probe,addresses) if row is not None]
        return dict(cidr=str(network),port=port,checked=len(addresses),candidates=found,
                    message='No credentials or application requests were sent. An open port is not proof of a Grove worker.')
    finally:_gate.release()


def check(root):
    from cluster_client import Cluster, WorkerConnectionError
    root=Path(root)
    if not (root/'cluster.json').exists():
        return dict(workers=[],message='No registered workers yet. Scan a range you administer or add a private enrollment file.')
    if not _gate.acquire(blocking=False):raise ValueError('A network check is already running')
    try:
        try:
            own_version=Path(__file__).resolve().with_name('VERSION').read_text(encoding='utf8').strip()[:40]
        except (OSError,ValueError):
            own_version='unknown'
        cluster=Cluster(root/'cluster.json',root/'grove-data/improvement')
        def inspect(worker):
            result=dict(id=worker['id'],url=worker['url'])
            try:
                caps=cluster.request(worker,'/v1/capabilities',monitor=True)
                if caps.get('protocol')!=1:raise ValueError('Unsupported worker protocol')
                host=caps.get('host')
                if not isinstance(host,dict):host={}
                result.update(state='paused' if caps.get('paused') else 'busy' if caps.get('busy') else 'reachable',
                              busy=caps.get('busy') is True,paused=caps.get('paused') is True,
                              tests=caps.get('tests') is True,
                              queue_blocked=isinstance(caps.get('queue'),dict) and caps['queue'].get('blocked_unknown') is True,
                              queue_degraded=isinstance(caps.get('queue'),dict) and caps['queue'].get('degraded') is True,
                              grove_version=caps.get('grove_version') if isinstance(caps.get('grove_version'),str) else 'unknown',
                              models=[tag[:200] for tag in caps.get('models',[])[:20] if isinstance(tag,str)] if isinstance(caps.get('models'),list) else [],
                              host={key:value for key,value in host.items() if key in
                                    ('cpus','memory_total_bytes','memory_available_bytes','load_average','disk_free_bytes')})
                # Version/payload skew explains later job failures better than
                # discovering it one dropped download at a time.
                payload=caps.get('payload') if isinstance(caps.get('payload'),dict) else {}
                missing=[name for name in payload.get('missing',[]) if isinstance(name,str)][:10] if isinstance(payload.get('missing'),list) else []
                result['payload_complete']=payload.get('complete') is True and not missing
                warnings=[]
                if own_version!='unknown' and result['grove_version'] not in ('unknown',own_version):
                    warnings.append('Grove '+result['grove_version']+' differs from coordinator '+own_version+'; update the worker folder')
                if missing:
                    warnings.append('worker folder is missing files: '+', '.join(missing))
                if warnings:result['warnings']=warnings
            except WorkerConnectionError as error:
                result.update(state='offline',problem=error.code,message=str(error))
            except (ValueError,TypeError,AttributeError):
                result.update(state='offline',problem='protocol',message='Worker capabilities could not be validated')
            return result
        with ThreadPoolExecutor(max_workers=4) as pool:workers=list(pool.map(inspect,cluster.workers))
        return dict(workers=workers,checked_at=datetime.now(timezone.utc).isoformat(),
                    message='Registered-worker snapshot only. No jobs were started; owner pause does not block these read-only checks.')
    finally:_gate.release()
