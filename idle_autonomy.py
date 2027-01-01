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
    lock_path = root/'user-activity.lock'
    if lock_path.is_symlink():
        raise ValueError('Activity lock must not be a symlink')
    with lock_path.open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        try:
            marker = root/'user-activity.json'
            if not marker.is_symlink():
                with marker.open('rb') as stream:
                    raw = stream.read(1025)
                if len(raw) > 1024:
                    raise ValueError('Oversized activity marker')
                previous = json.loads(raw)['time']
                if type(previous) in (int,float) and math.isfinite(previous):
                    timestamp=max(timestamp,previous)
        except (OSError,ValueError,KeyError,TypeError):
            pass  # A real activity event can repair a missing/corrupt marker.
        private_json(root/'user-activity.json',dict(time=timestamp))


def is_idle(root, settings, now):
    marker = Path(root)/'user-activity.json'
    if marker.is_symlink():
        raise ValueError('Activity marker must not be a symlink')
    with marker.open('rb') as stream:
        raw = stream.read(1025)
    if len(raw) > 1024:
        raise ValueError('Oversized activity marker')
    activity = json.loads(raw)['time']
    if type(activity) not in (int, float) or not math.isfinite(activity):
        raise ValueError('Invalid activity time')
    return settings['enabled'] and now-activity >= settings['idle_seconds']


def idle_checkpoint(root):
    """Only idle-launched processes obey this; daily/manual jobs do not."""
    if os.environ.get('GROVE_IDLE_RUN') != '1':
        return
    from autonomy_control import IdleYielded
    root = Path(root)
    try:
        policy_path = root.parent/'autonomy-settings.json'
        if policy_path.is_symlink():
            raise ValueError('Idle settings must not be a symlink')
        with policy_path.open('rb') as stream:
            raw = stream.read(65537)
        if len(raw) > 65536:
            raise ValueError('Oversized idle settings')
        policy = json.loads(raw)
        if (not isinstance(policy, dict) or type(policy.get('enabled')) is not bool or
                type(policy.get('idle_seconds')) is not int or
                not 60 <= policy['idle_seconds'] <= 86400):
            raise ValueError('Invalid idle policy')
        if not policy['enabled']:
            raise IdleYielded('disabled')
        idle = is_idle(root, policy, time.time())
    except IdleYielded:
        raise
    except (OSError, ValueError, KeyError, TypeError):
        raise IdleYielded('activity_unavailable') from None
    if not idle:
        raise IdleYielded('waiting_for_idle')


def _thermal_hold(source):
    """Message while the host is too hot/throttled for idle work, else None.

    A Pi 5 in a closed case throttles hard under sustained inference;
    deferring costs nothing (later ticks retry) and avoids cooking the
    board or corrupting SD writes. GROVE_THERMAL_MAX_C overrides the
    80C default; unknown temperature never blocks.
    """
    try:
        limit = float(os.environ.get('GROVE_THERMAL_MAX_C', '80'))
    except ValueError:
        limit = 80.0
    try:
        from improvement_planner import thermal_state
        thermal = thermal_state()
    except Exception:
        return None
    if not isinstance(thermal, dict):
        return None
    celsius = thermal.get('celsius')
    flags = thermal.get('throttled')
    hot = isinstance(celsius, (int, float)) and celsius >= limit
    throttled = isinstance(flags, dict) and bool(flags.get('throttled_now') or flags.get('capped_now'))
    if not hot and not throttled:
        return None
    parts = []
    if hot:
        parts.append('%sC at/above the %gC limit' % (celsius, limit))
    if throttled:
        parts.append('the SoC is throttled/capped')
    return 'Idle work waits while ' + ' and '.join(parts) + '; later ticks retry automatically.'


def _worker_tests_ready(inventory, workers):
    """True when any enrolled worker's live capabilities offer tests."""
    try:
        from cluster_client import Cluster
        cluster = Cluster(inventory, Path(inventory).parent/'grove-data'/'improvement')
    except Exception:
        return False
    for worker in workers:
        try:
            caps = cluster.request(worker, '/v1/capabilities', monitor=True)
        except Exception:
            continue
        if isinstance(caps, dict) and caps.get('tests') is True:
            return True
    return False


def _offload_inventory(source):
    """Inventory for automatic test offload, or None (all fail-closed).

    Requires the GROVE_IDLE_TEST_WORKERS=1 opt-in. A worker with a ready
    test runner (live capabilities, or the enrollment-time hint) in the
    default source inventory qualifies; the spawned idle child receives
    it via GROVE_IDLE_CLUSTER_TESTS.
    """
    if os.environ.get('GROVE_IDLE_TEST_WORKERS') != '1':
        return None
    inventory = Path(source)/'cluster.json'
    if not inventory.is_file():
        return None
    try:
        from cluster_client import load_inventory
        workers = load_inventory(inventory)
    except Exception:
        return None
    if _worker_tests_ready(inventory, workers):
        return str(inventory)
    if any(worker.get('test_image_configured') is True for worker in workers):
        return str(inventory)
    return None


class IdleScheduler:
    def __init__(self, source, root, spawn=subprocess.Popen, runner_check=None):
        self.source = Path(source).resolve()
        self.root = Path(root).resolve()
        self.spawn = spawn
        self.runner_check = runner_check
        self.runner_cache = None
        self.process = self.log = None
        self.state = self.root/'improvement/idle-scheduler.json'
        self.started_monotonic = 0

    def _signal(self, force=False):
        killpg = getattr(os, 'killpg', None)
        if callable(killpg):
            killpg(self.process.pid, getattr(signal, 'SIGKILL', signal.SIGTERM) if force else signal.SIGTERM)
        elif force:
            self.process.kill()
        else:
            self.process.terminate()

    def stop_job(self):
        """Only terminate our own child, never a persisted or remote PID."""
        code = None
        if self.process is not None:
            code = self.process.poll()
            if code is None:
                try:
                    self._signal()
                    code = self.process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    try:
                        self._signal(force=True)
                    except ProcessLookupError:
                        pass
                    try:
                        code = self.process.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        return None  # Keep supervising; do not lose a live child.
                except ProcessLookupError:
                    try:
                        code = self.process.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        return None
            self.process = None
        if self.log:
            self.log.close()
            self.log = None
        return code

    @staticmethod
    def _last(previous, day=None):
        if not isinstance(previous, dict):
            return {}
        result = {key:previous[key] for key in ('last_exit_code','last_exit_state','finished') if key in previous}
        if type(result.get('last_exit_code')) is not int:
            result.pop('last_exit_code', None)
        if result.get('last_exit_state') not in ('completed', 'failed', 'timed_out', 'interrupted'):
            result.pop('last_exit_state', None)
        if type(result.get('finished')) not in (int, float) or not math.isfinite(result['finished']):
            result.pop('finished', None)
        if previous.get('day') == day and isinstance(previous.get('last_launch_error'), str):
            result['last_launch_error'] = previous['last_launch_error'][:300]
        return result

    def _runner(self, plan, now):
        from autonomy_runtime import RunnerSetupError
        from daily_improvement import runner_admission
        from autonomy_workflows import static_only
        if static_only(plan):return None,None
        cluster = plan.get('cluster') or {}
        key = ('cluster', cluster.get('inventory')) if cluster.get('tests') else ('local', os.environ.get('GROVE_CODE_TEST_IMAGE', ''))
        if self.runner_cache and self.runner_cache[0] == key and 0 <= now-self.runner_cache[1] < 60:
            return self.runner_cache[2], self.runner_cache[1]+60 if self.runner_cache[2] else None
        error = None
        try:
            result = (self.runner_check or runner_admission)(plan, self.source)
            if result is False:
                raise RunnerSetupError('The isolated test runner is unavailable.')
        except RunnerSetupError as failure:
            error = str(failure)[:300]
        self.runner_cache = (key, now, error)
        return error, now+60 if error else None

    def _status(self, day, runs, state, launched, previous, *, message=None, retry_after=None,
                budget_invalid=False, last_launch_error=None):
        data = dict(day=day, runs=runs, state=state, launched=launched, **self._last(previous, day))
        if message:
            data['message'] = str(message).replace('\n', ' ').replace('\r', ' ')[:300]
        if type(retry_after) in (int, float) and math.isfinite(retry_after):
            data['retry_after'] = retry_after
        if budget_invalid:
            data['budget_invalid'] = True
        if last_launch_error:
            data['last_launch_error'] = str(last_launch_error)[:300]
        private_json(self.state, data)
        return data

    def _notify(self, key, kind, title, detail):
        """Best-effort dashboard inbox post; never disturbs scheduling."""
        try:
            import inbox
            inbox.post(self.root, kind, title, detail, key=key)
        except Exception:
            pass

    def _finish(self, state, now, code=None):
        try:
            if not self.state.exists():
                return
            with (self.state.parent/'idle-reservation.lock').open('a') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                data = json.loads(self.state.read_text())
                if not isinstance(data, dict) or data.get('state') != 'running' or data.get('owner_pid', os.getpid()) != os.getpid():
                    return
                data.pop('owner_pid', None)
                data.update(state=state, last_exit_state=state, finished=now)
                if state == 'failed':
                    data['message'] = 'The idle process exited unsuccessfully; inspect idle-run.log and the latest experiment report.'
                elif state == 'timed_out':
                    data['message'] = 'The idle process exceeded 30 minutes and was terminated; inspect idle-run.log and retained experiment evidence.'
                else:
                    data.pop('message', None)
                if type(code) is int:
                    data['last_exit_code'] = code
                else:
                    data.pop('last_exit_code', None)
                private_json(self.state, data)
                titles = dict(completed='Idle run completed', failed='Idle run failed',
                              timed_out='Idle run timed out', interrupted='Idle run interrupted')
                detail = data.get('message') or 'Open Activity for the latest experiment report.'
                self._notify('idle-finish-%d' % int(now), 'idle_run',
                             titles.get(state, 'Idle run ' + str(state)), detail)
        except (OSError, ValueError):
            pass  # The child was reaped; unreadable scheduler state still fails closed.

    def tick(self, now=None, *, allow_start=True):
        now = time.time() if now is None else now
        if type(now) not in (int, float) or not math.isfinite(now):
            raise ValueError('Invalid scheduler time')
        if self.process is not None:
            code = self.process.poll()
            if code is None:
                if time.monotonic()-self.started_monotonic >= 1800:
                    code = self.stop_job()
                    self._finish('timed_out', now, code)
                return
            self.stop_job()
            self._finish('completed' if code == 0 else 'failed', now, code)
        if not allow_start:
            return
        try:
            from consolidation import maybe_maintain
            maybe_maintain(self.root, now)
        except Exception:
            pass  # Self-maintenance must never disturb scheduling.
        self.state.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if self.state.is_symlink():
            raise ValueError('Idle scheduler state must not be a symlink')
        reservation = self.state.parent/'idle-reservation.lock'
        if reservation.is_symlink():
            raise ValueError('Idle reservation lock must not be a symlink')
        # Serialize reservations across dashboards. The runner separately holds
        # active.lock for its entire lifetime, including a recovered child.
        with reservation.open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            day = datetime.fromtimestamp(now, timezone.utc).date().isoformat()
            previous = {}
            runs = 0
            launched = 0
            try:
                if self.state.exists():
                    with self.state.open('rb') as stream:
                        raw = stream.read(8193)
                    if len(raw) > 8192:
                        raise ValueError('Idle scheduler state is too large')
                    previous = json.loads(raw)
                    if not isinstance(previous, dict):
                        raise ValueError('Invalid scheduler state')
                if previous.get('day') == day:
                    runs = previous.get('runs', 0)
                if type(runs) is not int or not 0 <= runs <= 24:
                    raise ValueError('Invalid daily launch budget')
                launched = previous.get('launched', 0)
                if type(launched) not in (int, float) or not math.isfinite(launched) or launched < 0:
                    raise ValueError('Invalid reservation timestamp')
            except (OSError, ValueError, TypeError):
                if not isinstance(previous, dict):
                    previous = {}
                if type(launched) not in (int, float) or not math.isfinite(launched) or launched < 0:
                    launched = 0
                self._status(day, 24, 'configuration_error', launched, previous, budget_invalid=True,
                             message='Idle scheduler state is invalid; no new launches today. Inspect and repair local scheduler state before retrying.')
                self._notify('config-error-' + day, 'attention', 'Idle scheduler configuration error',
                             'Idle scheduler state is invalid; no new launches today. Inspect and repair local scheduler state before retrying.')
                return
            if previous.get('day') == day and previous.get('budget_invalid') is True:
                self._status(day, 24, 'configuration_error', launched, previous, budget_invalid=True,
                             message='Idle scheduler state was invalid; no new launches today. Inspect and repair local scheduler state before retrying.')
                self._notify('config-error-' + day, 'attention', 'Idle scheduler configuration error',
                             'Idle scheduler state was invalid; no new launches today. Inspect and repair local scheduler state before retrying.')
                return
            try:
                active_path = self.state.parent/'active.lock'
                if active_path.is_symlink():
                    raise ValueError('Improvement lock must not be a symlink')
                with active_path.open('a') as active:
                    try:
                        fcntl.flock(active, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        return
                # Never retry an unknown reservation within the child lifetime.
                # Once that window has elapsed and the active lock is free, keep
                # the uncertainty visible without claiming the child exited.
                if previous.get('state') == 'running':
                    if now-launched < 1800:
                        return
                    previous = dict(previous, last_exit_state='interrupted', finished=now)
                    previous.pop('last_exit_code', None)
                plan = json.loads((self.source/'improvement.json').read_text())
                if not isinstance(plan, dict):
                    raise ValueError('improvement.json must contain an object')
                from daily_improvement import validate_plan
                validate_plan(plan)
                settings = load(self.root, plan)
                if not (self.root/'autonomy-settings.json').exists():
                    settings = ensure_defaults(self.root, plan)
                from autonomy_control import read_control
                control = read_control(self.state.parent)
                scoped = goal_plan(plan, settings)
                reason = message = None
                if control['paused']:
                    reason = 'owner_control_unavailable' if control.get('error') else 'owner_paused'
                    message = control.get('error')
                elif not settings['enabled']:
                    reason = 'disabled'
                else:
                    try:
                        idle = is_idle(self.state.parent, settings, now)
                    except (OSError, ValueError, KeyError, TypeError):
                        self._status(day, runs, 'activity_unavailable', launched, previous,
                                     message='Dashboard inactivity could not be confirmed; interact with Grove to restore its activity marker.')
                        return
                    if not idle:
                        reason = 'waiting_for_idle'
                    if not reason:
                        hold = _thermal_hold(self.source)
                        if hold:
                            reason, message = 'waiting_for_idle', hold
                if not reason:
                    from autonomy_store import Store
                    from autonomy_runtime import run_maintenance
                    for approval in Store(self.state.parent, readonly=True).rows('maintenance', 100):
                        if not approval['used'] and approval['starts'] <= now <= approval['ends']:
                            run_maintenance(self.state.parent, approval['id'], now=now)
                if not reason and runs >= settings['daily_runs']:
                    reason = 'daily_budget_used'
                if not reason and not scoped['tasks']:
                    reason = 'no_eligible_goals'
                chosen=None
                resume_task=None
                if not reason and plan.get('resume_checkpoints',True):
                    from autonomy_checkpoint import resumable
                    match=resumable(self.state.parent,self.source,scoped['tasks'],scoped)
                    if match:resume_task=match[3]
                # No plan-named model is not fatal: model_admission's
                # choose() falls back to the smallest installed
                # autonomy-capable model (see autonomy_runtime).
                if not reason:
                    from autonomy_runtime import ModelSetupError
                    from daily_improvement import model_admission
                    try:
                        _, choose, _ = model_admission(self.source, self.state.parent, plan, self.root)
                    except ModelSetupError as error:
                        reason, message = 'needs_model_setup', str(error)
                    else:
                        if resume_task:
                            try:
                                if not choose(resume_task):raise ModelSetupError('The checkpoint task has no explicitly configured model.')
                                chosen={'task':resume_task}
                            except ModelSetupError as error:
                                reason, message = 'needs_model_setup', str(error)
                        elif plan.get('autonomous_planner'):
                            from improvement_planner import host_profile, read_history, select_task
                            chosen, backlog = select_task(self.source, scoped['tasks'], read_history(self.state.parent),
                                                          host_profile(self.source), exclude_pending=True, model_for_task=choose,
                                                          cooldown=plan.get('failure_cooldown_seconds',0),now=datetime.fromtimestamp(now,timezone.utc))
                            if chosen is None:
                                if backlog and all(row.get('blocked') == 'cooldown' for row in backlog):
                                    reason='cooldown';message='Owner-configured failure cooldown is active; inspect prior evidence.'
                                elif backlog and all(row.get('blocked') == 'pending_review' for row in backlog):
                                    reason = 'pending_review'
                                else:
                                    reason = 'needs_model_setup'
                                    message = next((row['model_error'] for row in backlog if row.get('model_error')),
                                                   'No eligible goal has an explicitly configured coding model for its task and resources.')
                        else:
                            for task in scoped['tasks']:
                                try:
                                    if choose(task):
                                        break
                                except ModelSetupError as error:
                                    message = str(error)
                            else:
                                reason = 'needs_model_setup'
                if reason:
                    self._status(day, runs, reason, launched, previous, message=message)
                    return
                if launched and now-launched < 300:
                    if previous.get('last_launch_error') and previous.get('day') == day:
                        self._status(day, runs, 'launch_failed', launched, previous,
                                     message=previous['last_launch_error'], retry_after=launched+300)
                    return
                runner_plan=dict(plan,tasks=[chosen['task']]) if chosen else scoped
                runner_error, runner_retry = self._runner(runner_plan, now)
                offload = None
                if runner_error:
                    # Local runner unavailable: with the owner's opt-in, an
                    # enrolled worker with a ready test runner can execute
                    # this plan's tests instead (the child merges the
                    # inventory via GROVE_IDLE_CLUSTER_TESTS).
                    offload = _offload_inventory(self.source)
                    if offload:
                        runner_plan = dict(runner_plan, cluster=dict((runner_plan.get('cluster') or {}), inventory=offload, tests=True))
                        runner_error, runner_retry = self._runner(runner_plan, now)
                if runner_error:
                    self._status(day, runs, 'needs_runner_setup', launched, previous,
                                 message=runner_error, retry_after=runner_retry)
                    self._notify('runner-setup-' + day, 'attention',
                                 'Idle work needs a test runner', runner_error)
                    return
                logfile = self.state.parent/'idle-run.log'
                if logfile.is_symlink() or logfile.with_suffix('.previous.log').is_symlink():
                    raise ValueError('Idle diagnostic logs must not be symlinks')
                # Count attempted launches, including failures, against budget.
                runs += 1
                previous.pop('last_launch_error', None)
                private_json(self.state, dict(day=day, runs=runs, state='running', launched=now,
                                              owner_pid=os.getpid(), **self._last(previous, day)))
                try:
                    # This is diagnostic output, not the durable evidence archive.
                    if logfile.exists() and logfile.stat().st_size > 1024*1024:
                        logfile.replace(logfile.with_suffix('.previous.log'))
                    self.log = logfile.open('ab')
                    process = self.spawn(
                        [sys.executable, '-B', str(self.source/'daily_improvement.py'),
                         '--state', str(self.state.parent), '--idle'], cwd=self.source,
                        env=dict(os.environ, GROVE_IDLE_RUN='1', **({'GROVE_IDLE_CLUSTER_TESTS': offload} if offload else {})), start_new_session=os.name != 'nt',
                        # Windows has no nice(): start the idle job below normal
                        # priority so it never outranks chat or the desktop,
                        # even before it lowers itself.
                        creationflags=getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0),
                        stdin=subprocess.DEVNULL, stdout=self.log, stderr=self.log)
                    if not callable(getattr(process, 'poll', None)):
                        raise ValueError('The idle process could not be started')
                    self.process = process
                    self.started_monotonic = time.monotonic()
                except Exception as error:
                    if self.log:
                        self.log.close()
                        self.log = None
                    message = 'Idle process could not start: '+(str(error) or type(error).__name__)
                    self._status(day, runs, 'launch_failed', now, previous, message=message, retry_after=now+300,
                                 last_launch_error=message)
                    self._notify('launch-failed-' + day, 'attention',
                                 'Idle process could not start', message)
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
                from autonomy_control import IdleYielded, OwnerPaused
                if self.log:
                    self.log.close()
                    self.log = None
                if isinstance(error, OwnerPaused):
                    reason = error.reason if isinstance(error, IdleYielded) or error.reason == 'owner_control_unavailable' else 'owner_paused'
                    self._status(day, runs, reason, launched, previous, message=str(error))
                else:
                    self._status(day, runs, 'configuration_error', launched, previous,
                                 message=str(error) or 'Inspect local autonomy settings and the improvement plan.')
                    self._notify('config-error-' + day, 'attention', 'Idle scheduler configuration error',
                                 str(error) or 'Inspect local autonomy settings and the improvement plan.')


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
