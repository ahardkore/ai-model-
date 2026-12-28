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


def public_health(caps):
    """Temperature and recent-reply figures from a worker, validated; anything else is dropped."""
    def number(value, low, high):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        return value if low <= value <= high else None
    host = caps.get('host') if isinstance(caps.get('host'), dict) else {}
    replies = caps.get('recent_replies') if isinstance(caps.get('recent_replies'), dict) else {}
    clean = {}
    for key, high in (('replies_ok', 10**9), ('replies_failed', 10**9)):
        value = number(replies.get(key), 0, high)
        if value is not None:
            clean[key] = int(value)
    if isinstance(replies.get('last_reply_ok'), bool):
        clean['last_reply_ok'] = replies['last_reply_ok']
    for key, high in (('last_reply_seconds', 3600), ('last_reply_at', 4e10)):
        value = number(replies.get(key), 0, high)
        if value is not None:
            clean[key] = value
    return dict(temperature_c=number(host.get('temperature_c'), -40, 125),
                recent_replies=clean if 'replies_ok' in clean else {})


def check(root):
    from cluster_client import Cluster, WorkerConnectionError
    root=Path(root)
    if not (root/'cluster.json').exists():
        return dict(workers=[],message='No registered workers yet. Scan a range you administer or add a private enrollment file.')
    if not _gate.acquire(blocking=False):raise ValueError('A network check is already running')
    try:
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
                              models=[tag[:200] for tag in caps.get('models',[])[:20] if isinstance(tag,str)] if isinstance(caps.get('models'),list) else [],
                              host={key:value for key,value in host.items() if key in
                                    ('cpus','memory_total_bytes','memory_available_bytes','load_average','disk_free_bytes')},
                              **public_health(caps))
            except WorkerConnectionError as error:
                result.update(state='offline',problem=error.code,message=str(error))
            except (ValueError,TypeError,AttributeError):
                result.update(state='offline',problem='protocol',message='Worker capabilities could not be validated')
            return result
        with ThreadPoolExecutor(max_workers=4) as pool:workers=list(pool.map(inspect,cluster.workers))
        return dict(workers=workers,checked_at=datetime.now(timezone.utc).isoformat(),
                    message='Registered-worker snapshot only. No jobs were started; owner pause does not block these read-only checks.')
    finally:_gate.release()
