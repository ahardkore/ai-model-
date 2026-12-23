"""Authenticated registered-worker heartbeats and credential-free health status."""
from concurrent.futures import ThreadPoolExecutor
import json
import math
from pathlib import Path
import threading
import time

from cluster_setup import private_json


MESSAGES={
    'healthy':'Registered-worker monitoring completed successfully.',
    'disabled':'No registered-worker monitoring is configured.',
    'configuration':'Worker monitoring configuration could not be read or validated. Inspect local configuration.',
    'state_unavailable':'Worker monitoring state is unavailable. Inspect local storage and permissions.',
    'worker_unavailable':'One or more registered workers are unreachable or in connection backoff.',
    'monitor_error':'Worker monitoring could not complete. Inspect local configuration and worker status.',
    'stale':'Worker monitoring has not reported recently; previous results may be stale.',
    'not_started':'No worker-monitor status has been recorded yet.',
    'unavailable':'Worker-monitor status is unreadable; previous results must not be assumed current.',
}


def heartbeat(cluster, now=None):
    now=time.time() if now is None else now
    def check(worker):
        previous=cluster.store.get('heartbeat',worker['id']) or {}
        if now<previous.get('retry_after',0):return 'skipped'
        try:
            caps=cluster.request(worker,'/v1/capabilities',monitor=True)
            cluster.store.put('heartbeat',worker['id'],dict(last_seen=now,failures=0,retry_after=0,capabilities=caps))
            return 'healthy'
        except ValueError as error:
            failures=min(8,previous.get('failures',0)+1)
            category=getattr(error,'code','protocol')
            if category not in ('authentication','certificate','offline','timeout','protocol'):category='protocol'
            cluster.store.put('heartbeat',worker['id'],dict(last_seen=previous.get('last_seen'),failures=failures,
                              retry_after=now+min(300,2**failures),category=category))
            return 'failed'
    with ThreadPoolExecutor(max_workers=4) as pool:
        outcomes=list(pool.map(check,cluster.workers))
    return {key:outcomes.count(key) for key in ('healthy','failed','skipped')}


def snapshot(store, now=None):
    now=time.time() if now is None else now
    return [dict(row,stale=row.get('last_seen') is None or now-row['last_seen']>180)
            for row in store.rows('heartbeat',16)]


def monitor_status(root, now=None):
    """Read an allowlisted status even if the main ledger cannot be opened."""
    now=time.time() if now is None else now
    try:
        with (Path(root)/'worker-monitor.json').open('rb') as stream:raw=stream.read(8193)
        if len(raw)>8192:raise ValueError('Oversized monitor status')
        data=json.loads(raw)
        if not isinstance(data,dict) or data.get('category') not in MESSAGES:
            raise ValueError('Invalid monitor status')
        if data.get('state') not in ('healthy','degraded','disabled'):raise ValueError('Invalid monitor state')
        result={key:data[key] for key in ('state','category','last_attempt','last_success','healthy','failed','skipped') if key in data}
        for key in ('last_attempt','last_success'):
            if key in result and result[key] is not None and (
                    type(result[key]) not in (int,float) or not math.isfinite(result[key])):
                raise ValueError('Invalid monitor timestamp')
        if type(result.get('last_attempt')) not in (int,float):raise ValueError('Missing monitor timestamp')
        if now-result['last_attempt']>180:
            result.update(state='degraded',category='stale')
        result['message']=MESSAGES[result['category']]
        return result
    except FileNotFoundError:
        return dict(state='not_started',category='not_started',message=MESSAGES['not_started'])
    except (OSError,ValueError,KeyError,TypeError):
        return dict(state='degraded',category='unavailable',message=MESSAGES['unavailable'])


def run_once(source, root, now=None):
    """One bounded monitoring pass. Persist only fixed categories, never errors."""
    now=time.time() if now is None else now
    state_root=Path(root)/'improvement'
    previous=monitor_status(state_root,now)
    health=dict(state='degraded',category='configuration',last_attempt=now,
                last_success=previous.get('last_success'),healthy=0,failed=0,skipped=0)
    phase='configuration'
    try:
        with (Path(source)/'improvement.json').open('rb') as stream:raw=stream.read(65537)
        if len(raw)>65536:raise ValueError('Oversized plan')
        plan=json.loads(raw)
        inventory=plan.get('cluster',{}).get('inventory')
        if not inventory:
            health.update(state='disabled',category='disabled')
        else:
            from cluster_client import Cluster
            path=Path(inventory)
            if not path.is_absolute():path=Path(source)/path
            # Validate configuration separately so private error strings and
            # credential paths are never copied into the public status.
            from cluster_client import load_inventory
            load_inventory(path)
            phase='state_unavailable'
            cluster=Cluster(path,state_root)
            outcomes=heartbeat(cluster,now)
            phase='monitor_error'
            cluster.reconcile()
            health.update(outcomes)
            if outcomes['failed'] or outcomes['skipped']:
                health.update(state='degraded',category='worker_unavailable')
            else:
                health.update(state='healthy',category='healthy',last_success=now)
    except (OSError,ValueError,TypeError,AttributeError,KeyError):
        health.update(state='degraded',category=phase)
    private_json(state_root/'worker-monitor.json',health)
    return monitor_status(state_root,now)


def start(source, root, stop):
    def loop():
        while not stop.is_set():
            try:
                run_once(source,root)
            except (OSError,ValueError):
                # If status cannot be persisted, its last-attempt timestamp
                # ages into a visible degraded/stale status instead of healthy.
                pass
            stop.wait(60)
    thread=threading.Thread(target=loop,name='grove-worker-heartbeats',daemon=True)
    thread.start()
    return thread
