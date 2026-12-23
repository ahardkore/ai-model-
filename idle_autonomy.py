"""Idle-only development scheduling. User activity wins at runner checkpoints."""
from datetime import datetime, timezone
import file_locks as fcntl
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time

from cluster_setup import private_json
from autonomy_settings import load, goal_plan, ensure_defaults


def note_activity(root, now=None):
    root = Path(root)/'improvement'
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    timestamp=time.time() if now is None else now
    if type(timestamp) not in (int,float) or not math.isfinite(timestamp):
        raise ValueError('Invalid activity time')
    with (root/'user-activity.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        try:
            with (root/'user-activity.json').open('rb') as stream:
                previous=json.loads(stream.read(1024))['time']
            if type(previous) in (int,float) and math.isfinite(previous):
                timestamp=max(timestamp,previous)
        except (OSError,ValueError,KeyError,TypeError):
            pass  # A real activity event can repair a missing/corrupt marker.
        private_json(root/'user-activity.json',dict(time=timestamp))


def is_idle(root, settings, now):
    with (Path(root)/'user-activity.json').open('rb') as stream:
        activity = json.loads(stream.read(1024))['time']
    if type(activity) not in (int, float) or not math.isfinite(activity):
        raise ValueError('Invalid activity time')
    return settings['enabled'] and now-activity >= settings['idle_seconds']


def idle_checkpoint(root):
    """Only idle-launched processes obey this; daily/manual jobs do not."""
    if os.environ.get('GROVE_IDLE_RUN') != '1':
        return
    from autonomy_control import OwnerPaused
    root = Path(root)
    try:
        with (root.parent/'autonomy-settings.json').open('rb') as stream:
            policy = json.loads(stream.read(65537))
        if (type(policy.get('enabled')) is not bool or
                type(policy.get('idle_seconds')) is not int or
                not 60 <= policy['idle_seconds'] <= 86400):
            raise ValueError('Invalid idle policy')
        if not is_idle(root, policy, time.time()):
            raise OwnerPaused('Idle work yielded to user activity or disabled settings.')
    except (OSError, ValueError, KeyError, TypeError):
        raise OwnerPaused('Idle work yielded because inactivity could not be confirmed.') from None


class IdleScheduler:
    def __init__(self, source, root, spawn=subprocess.Popen):
        self.source = Path(source).resolve()
        self.root = Path(root).resolve()
        self.spawn = spawn
        self.process = self.log = None
        self.state = self.root/'improvement/idle-scheduler.json'
        self.started_monotonic = 0

    def stop_job(self):
        """Only terminate our own child, never a persisted or remote PID."""
        if self.process is not None:
            if self.process.poll() is None:
                try:
                    os.killpg(self.process.pid, signal.SIGTERM)
                    self.process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(self.process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    self.process.wait(timeout=2)
                except ProcessLookupError:
                    self.process.wait(timeout=2)
            self.process = None
        if self.log:
            self.log.close()
            self.log = None

    def tick(self, now=None, *, allow_start=True):
        now = time.time() if now is None else now
        if self.process is not None:
            if self.process.poll() is None:
                if time.monotonic()-self.started_monotonic >= 1800:
                    self.stop_job()
                return
            self.stop_job()
        if not allow_start:return
        self.state.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        # Serialize reservations across dashboards. The runner separately holds
        # active.lock for its entire lifetime, including a recovered child.
        with (self.state.parent/'idle-reservation.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            day = datetime.fromtimestamp(now, timezone.utc).date().isoformat()
            previous = {}
            runs = 0
            try:
                if self.state.exists():
                    previous = json.loads(self.state.read_text())
                    if not isinstance(previous, dict):
                        raise ValueError('Invalid scheduler state')
                runs = previous.get('runs', 0) if previous.get('day') == day else 0
                if type(runs) is not int or runs < 0:
                    raise ValueError('Invalid daily budget')
                launched = previous.get('launched', 0)
                if type(launched) not in (int, float) or not math.isfinite(launched):
                    raise ValueError('Invalid reservation timestamp')
                with (self.state.parent/'active.lock').open('a') as active:
                    try:
                        fcntl.flock(active, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        return
                # Reservation covers the spawn-to-runner-lock gap. After a
                # coordinator restart an unknown launch is not blindly retried.
                if previous.get('state') == 'running' and now-launched < 1800:
                    if previous.get('owner_pid') != os.getpid():
                        return
                plan = json.loads((self.source/'improvement.json').read_text())
                settings = load(self.root, plan)
                if not (self.root/'autonomy-settings.json').exists():
                    settings=ensure_defaults(self.root,plan)
                from autonomy_control import read_control
                if settings['enabled'] and not read_control(self.state.parent)['paused'] and is_idle(self.state.parent,settings,now):
                    from autonomy_store import Store
                    from autonomy_runtime import run_maintenance
                    for approval in Store(self.state.parent,readonly=True).rows('maintenance',100):
                        if not approval['used'] and approval['starts']<=now<=approval['ends']:
                            run_maintenance(self.state.parent,approval['id'],now=now)
                reason = ('disabled' if not settings['enabled'] else
                          'owner_paused' if read_control(self.state.parent)['paused'] else
                          'waiting_for_idle' if not is_idle(self.state.parent, settings, now) else
                          'daily_budget_used' if runs >= settings['daily_runs'] else
                          'no_eligible_goals' if not goal_plan(plan,settings)['tasks'] else
                          'needs_model_setup' if not (plan.get('model') or plan.get('routing_models') or plan.get('cluster', {}).get('model')) else '')
                if reason:
                    private_json(self.state, dict(day=day, runs=runs, state=reason, launched=launched))
                    return
                if now-launched < 300:
                    return
                # Count attempted launches, including failures, against budget.
                runs += 1
                private_json(self.state, dict(day=day, runs=runs, state='running', launched=now, owner_pid=os.getpid()))
                # This is diagnostic output, not the durable evidence archive.
                logfile = self.state.parent/'idle-run.log'
                if logfile.exists() and logfile.stat().st_size > 1024*1024:
                    logfile.replace(logfile.with_suffix('.previous.log'))
                self.log = logfile.open('ab')
                self.process = self.spawn(
                    [sys.executable, '-B', str(self.source/'daily_improvement.py'),
                     '--state', str(self.state.parent), '--idle'], cwd=self.source,
                    env=dict(os.environ, GROVE_IDLE_RUN='1'), start_new_session=True,
                    stdin=subprocess.DEVNULL, stdout=self.log, stderr=self.log)
                self.started_monotonic = time.monotonic()
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                if self.log:
                    self.log.close()
                    self.log = None
                # A corrupt budget fails closed for the rest of the day.
                last_launch=previous.get('launched',now) if isinstance(previous,dict) else now
                if type(last_launch) not in (int,float) or not math.isfinite(last_launch):last_launch=now
                used=max(runs,24) if type(runs) is int and runs>=0 else 24
                private_json(self.state, dict(day=day, runs=used, state='configuration_error',
                                              launched=last_launch))


def start(source, root, busy=lambda: False):
    scheduler = IdleScheduler(source, root)
    stop = threading.Event()
    note_activity(root)
    from worker_monitor import start as start_monitor
    monitor=start_monitor(source,root,stop)

    def loop():
        try:
            while not stop.wait(15):
                try:
                    # Supervision must run even when foreground work remains
                    # busy (or busy-state inspection itself is unavailable).
                    scheduler.tick(allow_start=False)
                    if busy():
                        note_activity(root)
                    else:
                        scheduler.tick()
                except (OSError, ValueError):
                    # Unwritable local state must not start unaccounted work.
                    continue
        finally:
            scheduler.stop_job()
            stop.set()
            monitor.join(timeout=1)

    thread = threading.Thread(target=loop, name='grove-idle-autonomy', daemon=True)
    thread.start()
    return stop, thread
