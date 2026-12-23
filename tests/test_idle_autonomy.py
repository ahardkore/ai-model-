"""Offline idle scheduling: no models, services, network, or generated execution."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from autonomy_control import OwnerPaused
from autonomy_settings import defaults, goal_plan, load, save, validate
from daily_improvement import experiment
from idle_autonomy import IdleScheduler, idle_checkpoint, note_activity
from improvement_planner import task_id


class IdleAutonomy(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)/'data'
        self.source = Path(self.temp.name)/'source'
        self.source.mkdir()
        (self.source/'a.py').write_text('x = 1\n')
        self.plan = dict(model='configured', tasks=[dict(goal='Improve correctness', targets=['a.py'])])
        (self.source/'improvement.json').write_text(json.dumps(self.plan))
        self.settings = defaults(self.plan)
        self.settings=save(self.root, self.settings, self.plan)
        self.now = 1800000000
        note_activity(self.root, self.now-301)
        self.child = Mock(pid=999999)
        self.child.poll.return_value = None
        self.spawn = Mock(return_value=self.child)
        self.scheduler = IdleScheduler(self.source, self.root, self.spawn)
        self.addCleanup(self.scheduler.stop_job)

    def state(self):
        return json.loads(self.scheduler.state.read_text())

    def test_settings_round_trip_and_private_permissions(self):
        self.assertEqual(load(self.root, self.plan), self.settings)
        self.assertEqual((self.root/'autonomy-settings.json').stat().st_mode & 0o777, 0o600)
        for field, value in [('idle_seconds', True), ('daily_runs', 0), ('enabled', 'yes')]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate(dict(self.settings, **{field: value}), self.plan)
        duplicate = dict(self.settings, goals=self.settings['goals']*2)
        with self.assertRaises(ValueError):
            validate(duplicate, self.plan)
        invalid = dict(self.settings['goals'][0], task_id='arbitrary-shell-command')
        with self.assertRaises(ValueError):
            validate(dict(self.settings, goals=[invalid]), self.plan)

    def test_goal_identity_survives_priority_and_wording_edits(self):
        first = goal_plan(self.plan, self.settings)['tasks'][0]
        self.settings['goals'][0].update(text='Investigate an edge case', priority=5)
        second = goal_plan(self.plan, self.settings)['tasks'][0]
        self.assertEqual(task_id(first), task_id(second))
        self.assertEqual(second['targets'], ['a.py'])

    def test_only_idle_launches_and_budget_persists(self):
        note_activity(self.root, self.now)
        self.scheduler.tick(self.now)
        self.spawn.assert_not_called()
        self.assertEqual(self.state()['state'], 'waiting_for_idle')
        self.scheduler.tick(self.now+301)
        self.spawn.assert_called_once()
        self.assertIn('--idle', self.spawn.call_args.args[0])
        self.assertTrue(self.spawn.call_args.kwargs['start_new_session'])
        self.assertEqual(self.state()['runs'], 1)
        self.child.poll.return_value = 0
        self.settings['daily_runs'] = 1
        self.settings=save(self.root, self.settings, self.plan)
        self.scheduler.tick(self.now+602)
        self.assertEqual(self.state()['state'], 'daily_budget_used')
        self.assertEqual(self.spawn.call_count, 1)

    def test_checkpoint_yields_only_for_idle_child(self):
        with patch.dict(os.environ, GROVE_IDLE_RUN='1'), patch('idle_autonomy.time.time', return_value=self.now):
            idle_checkpoint(self.root/'improvement')
            note_activity(self.root, self.now)
            with self.assertRaises(OwnerPaused):
                idle_checkpoint(self.root/'improvement')
        with patch.dict(os.environ, GROVE_IDLE_RUN='0'):
            idle_checkpoint(self.root/'improvement')

    def test_unknown_launch_and_active_lock_prevent_resubmission(self):
        from cluster_setup import private_json
        day = datetime.fromtimestamp(self.now, timezone.utc).date().isoformat()
        private_json(self.scheduler.state, dict(day=day, runs=1, state='running',
                                              launched=self.now-100, owner_pid=-1))
        self.scheduler.tick(self.now)
        self.spawn.assert_not_called()
        import fcntl
        with (self.root/'improvement/active.lock').open('a') as active:
            fcntl.flock(active, fcntl.LOCK_EX)
            self.scheduler.tick(self.now+2000)
        self.spawn.assert_not_called()

    def test_launch_failure_consumes_budget_and_cooldown_survives_waiting(self):
        self.spawn.side_effect = OSError('unavailable')
        self.scheduler.tick(self.now)
        self.assertEqual(self.state()['state'], 'configuration_error')
        self.assertGreaterEqual(self.state()['runs'], 1)
        self.scheduler.tick(self.now+301)
        self.assertEqual(self.spawn.call_count, 1)

    def test_corrupt_state_and_nan_activity_fail_closed(self):
        self.scheduler.state.write_text('invalid')
        self.scheduler.tick(self.now)
        self.spawn.assert_not_called()
        self.scheduler.state.unlink()
        (self.root/'improvement/user-activity.json').write_text('{"time": NaN}')
        self.scheduler.tick(self.now)
        self.spawn.assert_not_called()

    def test_malformed_budget_types_fail_closed_without_crashing_scheduler(self):
        day=datetime.fromtimestamp(self.now,timezone.utc).date().isoformat()
        for data in ([],dict(day=day,runs='invalid'),dict(day=day,runs=0,launched=float('nan'))):
            self.scheduler.state.write_text(json.dumps(data))
            self.scheduler.tick(self.now)
            self.assertEqual(self.state()['state'],'configuration_error')
            self.assertEqual(self.state()['runs'],24)
        self.spawn.assert_not_called()

    def test_configured_routing_models_can_start_without_fixed_model(self):
        self.plan['model']=None
        self.plan['routing_models']=[{'name':'owner-configured-coding','tasks':['coding']}]
        (self.source/'improvement.json').write_text(json.dumps(self.plan))
        self.scheduler.tick(self.now)
        self.spawn.assert_called_once()
        self.assertEqual(self.state()['state'],'running')

    def test_busy_foreground_does_not_disable_monotonic_child_watchdog(self):
        with patch('idle_autonomy.time.monotonic',return_value=100):
            self.scheduler.tick(self.now)
        self.assertIs(self.scheduler.process,self.child)
        with patch('idle_autonomy.time.monotonic',return_value=1901), patch('idle_autonomy.os.killpg') as kill:
            # The wall clock moved backwards, but elapsed runtime still expired.
            self.scheduler.tick(self.now-3600,allow_start=False)
        kill.assert_called_once()
        self.child.wait.assert_called_once_with(timeout=2)
        self.assertIsNone(self.scheduler.process)
        self.assertEqual(self.spawn.call_count,1)

    def test_busy_scheduler_loop_still_performs_supervision(self):
        from idle_autonomy import start
        event=Mock()
        event.wait.side_effect=[False,True]
        scheduler=Mock()
        monitor=Mock()
        with patch('idle_autonomy.threading.Event',return_value=event), \
             patch('idle_autonomy.threading.Thread') as make_thread, \
             patch('idle_autonomy.IdleScheduler',return_value=scheduler), \
             patch('worker_monitor.start',return_value=monitor):
            make_thread.return_value.start.side_effect=lambda:make_thread.call_args.kwargs['target']()
            _,thread=start(self.source,self.root,busy=lambda:True)
            thread.start.assert_called_once()
        scheduler.tick.assert_called_once_with(allow_start=False)
        scheduler.stop_job.assert_called_once()
        monitor.join.assert_called_once_with(timeout=1)

    def test_disabled_or_unconfigured_never_starts(self):
        self.settings['enabled'] = False
        self.settings=save(self.root, self.settings, self.plan)
        self.scheduler.tick(self.now)
        self.assertEqual(self.state()['state'], 'disabled')
        self.spawn.assert_not_called()

    def test_idle_maintenance_executes_only_explicit_exact_cache_approval(self):
        import time
        from autonomy_runtime import approve_maintenance
        from autonomy_store import ArtifactCache
        now=time.time()
        cache=ArtifactCache(self.root/'improvement')
        key=cache.put({},'approved cache')
        other=cache.put({},'unapproved cache')
        approve_maintenance(self.root/'improvement',[key],now,now+60)
        (self.root/'improvement/user-activity.json').unlink()
        note_activity(self.root,now)
        self.scheduler.tick(now)
        self.assertIsNotNone(cache.get(key,{}))
        # Inactivity must be established before the exact approved operation.
        (self.root/'improvement/user-activity.json').write_text(json.dumps({'time':now-301}))
        self.scheduler.tick(now+1)
        self.assertIsNone(cache.get(key,{}))
        self.assertIsNotNone(cache.get(other,{}))

    def test_multiple_idle_reports_preserve_completed_evidence(self):
        plan = dict(self.plan, _idle_run=True)
        draft = Mock(return_value={'a.py': 'x = 1\n'})
        test = Mock(return_value={'status': 0, 'output': 'synthetic'})
        day = datetime(2026, 12, 22, tzinfo=timezone.utc)
        first = experiment(self.source, self.root/'improvement', plan, draft, test, now=day)
        second = experiment(self.source, self.root/'improvement', plan, draft, test, now=day)
        self.assertNotEqual(first['workspace'], second['workspace'])
        reports = list((self.root/'improvement').glob('????-??-??-*/report.json'))
        self.assertEqual(len(reports), 2)
        self.assertTrue(all(json.loads(path.read_text())['state'] == 'no_change' for path in reports))
