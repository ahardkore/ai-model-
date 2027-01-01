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
        (self.source/'settings.json').write_text(json.dumps({'models':{'configured':'ollama:configured',
            'owner-configured-coding':'ollama:configured','specialist':'ollama:specialist'}}))
        self.settings = defaults(self.plan)
        self.settings=save(self.root, self.settings, self.plan)
        self.now = 1800000000
        note_activity(self.root, self.now-301)
        self.child = Mock(pid=999999)
        self.child.poll.return_value = None
        self.spawn = Mock(return_value=self.child)
        self.runner_check = Mock(return_value='sha256:'+'a'*64)
        self.scheduler = IdleScheduler(self.source, self.root, self.spawn, runner_check=self.runner_check)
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
        from autonomy_control import IdleYielded
        with patch.dict(os.environ, GROVE_IDLE_RUN='1'), patch('idle_autonomy.time.time', return_value=self.now):
            idle_checkpoint(self.root/'improvement')
            note_activity(self.root, self.now)
            with self.assertRaises(IdleYielded) as caught:
                idle_checkpoint(self.root/'improvement')
            self.assertIsInstance(caught.exception,OwnerPaused)
            self.assertEqual(caught.exception.reason,'waiting_for_idle')
            self.settings['enabled']=False
            self.settings=save(self.root,self.settings,self.plan)
            (self.root/'improvement/user-activity.json').unlink()
            with self.assertRaises(IdleYielded) as caught:
                idle_checkpoint(self.root/'improvement')
            self.assertEqual(caught.exception.reason,'disabled')
            self.settings['enabled']=True
            self.settings=save(self.root,self.settings,self.plan)
            with self.assertRaises(IdleYielded) as caught:
                idle_checkpoint(self.root/'improvement')
            self.assertEqual(caught.exception.reason,'activity_unavailable')
            (self.root/'improvement/user-activity.json').write_text('{"time":NaN}')
            with self.assertRaises(IdleYielded) as caught:
                idle_checkpoint(self.root/'improvement')
            self.assertEqual(caught.exception.reason,'activity_unavailable')
        with patch.dict(os.environ, GROVE_IDLE_RUN='0'):
            idle_checkpoint(self.root/'improvement')

    def test_owner_pause_and_unreadable_control_are_not_idle_yields(self):
        from autonomy_control import IdleYielded, checkpoint, update_control
        state=self.root/'improvement'
        note_activity(self.root,self.now)
        with patch.dict(os.environ,GROVE_IDLE_RUN='1'), patch('idle_autonomy.time.time',return_value=self.now):
            update_control(state,paused=True)
            with self.assertRaises(OwnerPaused) as caught:
                checkpoint(state)
            self.assertNotIsInstance(caught.exception,IdleYielded)
            self.assertEqual(caught.exception.reason,'owner_paused')
            (state/'owner-control.json').write_text('broken')
            with self.assertRaises(OwnerPaused) as caught:
                checkpoint(state)
            self.assertEqual(caught.exception.reason,'owner_control_unavailable')
            self.assertIn('explicitly',str(caught.exception))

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

    def test_launch_failure_consumes_one_attempt_and_recovers_after_cooldown(self):
        self.spawn.side_effect = OSError('unavailable')
        self.scheduler.tick(self.now)
        self.assertEqual(self.state()['state'], 'launch_failed')
        self.assertEqual(self.state()['runs'], 1)
        self.assertIn('unavailable', self.state()['message'])
        self.assertEqual(self.state()['retry_after'], self.now+300)
        self.scheduler.tick(self.now+1)
        self.assertEqual(self.spawn.call_count, 1)
        note_activity(self.root, self.now+2)
        self.scheduler.tick(self.now+2)
        self.assertEqual(self.state()['state'], 'waiting_for_idle')
        self.assertIn('unavailable', self.state()['last_launch_error'])
        self.spawn.side_effect = None
        self.scheduler.tick(self.now+302)
        self.assertEqual(self.spawn.call_count, 2)
        self.assertEqual(self.state()['state'], 'running')
        self.assertEqual(self.state()['runs'], 2)
        self.assertNotIn('last_launch_error', self.state())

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
            self.assertTrue(self.state()['budget_invalid'])
        self.spawn.assert_not_called()

    def test_configured_routing_models_can_start_without_fixed_model(self):
        self.plan['model']=None
        self.plan['routing_models']=[{'name':'owner-configured-coding','tasks':['coding']}]
        (self.source/'improvement.json').write_text(json.dumps(self.plan))
        self.scheduler.tick(self.now)
        self.spawn.assert_called_once()
        self.assertEqual(self.state()['state'],'running')

    def test_scheduler_skips_task_without_route_and_starts_an_eligible_goal(self):
        (self.source/'b.py').write_text('y = 1\n')
        self.plan=dict(model=None,autonomous_planner=True,routing_models=[{'name':'specialist','tasks':['research']}],tasks=[
            dict(goal='Coding-only scope',targets=['a.py'],task_kind='coding'),
            dict(goal='Research scope',targets=['b.py'],task_kind='research')])
        (self.source/'improvement.json').write_text(json.dumps(self.plan))
        (self.root/'autonomy-settings.json').unlink()
        self.settings=save(self.root,defaults(self.plan),self.plan)
        self.scheduler.tick(self.now)
        self.spawn.assert_called_once()
        self.assertEqual(self.state()['state'],'running')

    def test_idle_known_models_fail_closed_then_recover_without_burning_launches(self):
        from chat_model_setup import GIB
        self.plan['model']='q7'
        (self.source/'improvement.json').write_text(json.dumps(self.plan))
        (self.source/'settings.json').write_text(json.dumps({'models':{'q7':'ollama:huihui_ai/qwen2.5-coder-abliterate:7b',
                                                                 'tiny':'ollama:qwen2.5:0.5b'}}))
        with patch('improvement_planner.host_profile',return_value={'memory_available_bytes':4*GIB}):
            self.scheduler.tick(self.now)
        self.spawn.assert_not_called();self.runner_check.assert_not_called()
        self.assertEqual(self.state()['state'],'needs_model_setup');self.assertEqual(self.state()['runs'],0)
        self.assertIn('8 GiB',self.state()['message']);self.assertIn('4 GiB',self.state()['message'])
        self.plan['model']='tiny'
        (self.source/'improvement.json').write_text(json.dumps(self.plan))
        with patch('improvement_planner.host_profile',return_value={'memory_available_bytes':64*GIB}):
            self.scheduler.tick(self.now)
        self.spawn.assert_not_called();self.runner_check.assert_not_called()
        self.assertIn('not suitable',self.state()['message']);self.assertEqual(self.state()['runs'],0)
        self.plan['model']='q7'
        (self.source/'improvement.json').write_text(json.dumps(self.plan))
        with patch('improvement_planner.host_profile',return_value={'memory_available_bytes':8*GIB}):
            self.scheduler.tick(self.now)
        self.spawn.assert_called_once();self.assertEqual(self.state()['runs'],1)

    def test_scheduler_records_child_exit_even_while_foreground_is_busy(self):
        self.scheduler.tick(self.now)
        self.child.poll.return_value=2
        self.scheduler.tick(self.now+1,allow_start=False)
        self.assertEqual(self.state()['state'],'failed')
        self.assertEqual(self.state()['last_exit_code'],2)
        self.assertIn('idle-run.log',self.state()['message'])
        self.assertIsNone(self.scheduler.process)
        note_activity(self.root,self.now+2)
        self.scheduler.tick(self.now+2)
        self.assertEqual(self.state()['state'],'waiting_for_idle')
        self.assertEqual(self.state()['last_exit_state'],'failed')
        self.assertEqual(self.state()['last_exit_code'],2)

    def test_idle_planner_does_not_launch_again_for_unchanged_pending_review(self):
        from cluster_setup import private_json
        from improvement_planner import source_digest
        self.plan['autonomous_planner']=True
        (self.source/'improvement.json').write_text(json.dumps(self.plan))
        task=goal_plan(self.plan,self.settings)['tasks'][0]
        identifier='2026-12-22-'+'a'*12
        folder=self.root/'improvement'/identifier
        folder.mkdir(parents=True)
        private_json(folder/'report.json',dict(day='2026-12-22',experiment_id=identifier,task_id=task_id(task),
            source_digest=source_digest(self.source,task),state='awaiting_review'))
        self.scheduler.tick(self.now)
        self.spawn.assert_not_called()
        self.assertEqual(self.state()['state'],'pending_review')
        self.assertEqual(self.state()['runs'],0)
        (self.source/'a.py').write_text('x = 2\n')
        self.scheduler.tick(self.now)
        self.spawn.assert_called_once()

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

    def test_invalid_plan_fails_closed_without_consuming_budget_and_recovers(self):
        original = dict(self.plan)
        self.plan['routing_models']=[{'name':'same'},{'name':'same'}]
        (self.source/'improvement.json').write_text(json.dumps(self.plan))
        self.scheduler.tick(self.now)
        self.spawn.assert_not_called()
        self.assertEqual(self.state()['state'],'configuration_error')
        self.assertEqual(self.state()['runs'],0)
        self.assertNotIn('budget_invalid',self.state())
        (self.source/'improvement.json').write_text(json.dumps(original))
        self.scheduler.tick(self.now)
        self.spawn.assert_called_once()
        self.assertEqual(self.state()['state'],'running')

    def test_unconfigured_model_is_visible_and_does_not_consume_a_launch(self):
        self.plan['model']='missing'
        (self.source/'improvement.json').write_text(json.dumps(self.plan))
        self.scheduler.tick(self.now)
        self.spawn.assert_not_called()
        self.assertEqual(self.state()['state'],'needs_model_setup')
        self.assertEqual(self.state()['runs'],0)
        self.assertIn('settings.json',self.state()['message'])
        (self.source/'settings.json').write_text(json.dumps({'models':{'missing':'ollama:installed'}}))
        self.scheduler.tick(self.now)
        self.spawn.assert_called_once()

    def test_model_fallback_picks_smallest_installed_coding_model(self):
        from autonomy_runtime import ModelSetupError, model_for_task
        from chat_model_setup import GIB
        configured = {'big':'ollama:huihui_ai/qwen2.5-coder-abliterate:14b',
                      'coder3':'ollama:huihui_ai/qwen2.5-coder-abliterate:3b',
                      'tiny':'ollama:qwen2.5:0.5b','custom':'ollama:custom'}
        # 8 GiB free: the 14B (16 GiB floor) and non-autonomy models are
        # skipped; the smallest sufficient installed coder wins.
        self.assertEqual(model_for_task({}, {}, configured, available_memory=8*GIB), 'coder3')
        # 3 GiB free: nothing fits the general floors.
        with self.assertRaises(ModelSetupError):
            model_for_task({}, {}, configured, available_memory=3*GIB)
        # Under the tight tier the 3B tight floor (2560 MiB) fits 3 GiB.
        with patch.dict(os.environ, {'GROVE_PROFILE': 'pi5-4gb'}):
            self.assertEqual(model_for_task({}, {}, configured, available_memory=3*GIB), 'coder3')
        # Custom/unknown models never qualify implicitly.
        with self.assertRaises(ModelSetupError) as raised:
            model_for_task({}, {}, {'custom':'ollama:custom'}, available_memory=64*GIB)
        self.assertIn('settings.json', str(raised.exception))
        # An explicit plan model that does not fit still fails closed; the
        # fallback never overrides an operator's explicit choice.
        with self.assertRaises(ModelSetupError):
            model_for_task({'model':'coder3'}, {}, configured, available_memory=3*GIB)

    def test_scheduler_launches_with_installed_model_when_plan_names_none(self):
        from chat_model_setup import GIB
        self.plan['model']=None
        (self.source/'improvement.json').write_text(json.dumps(self.plan))
        (self.source/'settings.json').write_text(json.dumps({'models':{
            'coder3':'ollama:huihui_ai/qwen2.5-coder-abliterate:3b'}}))
        with patch('improvement_planner.host_profile',return_value={'memory_available_bytes':8*GIB}):
            self.scheduler.tick(self.now)
        self.spawn.assert_called_once()
        self.assertEqual(self.state()['state'],'running');self.assertEqual(self.state()['runs'],1)

    def test_scheduler_launches_under_tight_tier_with_tight_floor(self):
        from chat_model_setup import GIB
        self.plan['model']=None
        (self.source/'improvement.json').write_text(json.dumps(self.plan))
        (self.source/'settings.json').write_text(json.dumps({'models':{
            'coder3':'ollama:huihui_ai/qwen2.5-coder-abliterate:3b'}}))
        # 3 GiB free is below the general 4 GiB floor but above the tight
        # 2560 MiB floor: refuses without the tier, launches with it.
        with patch('improvement_planner.host_profile',return_value={'memory_available_bytes':3*GIB}):
            self.scheduler.tick(self.now)
            self.spawn.assert_not_called()
            self.assertEqual(self.state()['state'],'needs_model_setup')
        with patch.dict(os.environ, {'GROVE_PROFILE': 'pi5-4gb'}), \
             patch('improvement_planner.host_profile',return_value={'memory_available_bytes':3*GIB}):
            self.scheduler.tick(self.now)
        self.spawn.assert_called_once()
        self.assertEqual(self.state()['state'],'running')

    def test_thermal_hold_reads_state_and_respects_limit(self):
        from idle_autonomy import _thermal_hold
        hot = dict(celsius=95.0, throttled=None)
        with patch('improvement_planner.thermal_state', return_value=hot):
            self.assertIn('95', _thermal_hold(self.source))
            with patch.dict(os.environ, {'GROVE_THERMAL_MAX_C': '100'}):
                self.assertIsNone(_thermal_hold(self.source))
        cool = dict(celsius=50.0, throttled=dict(throttled_now=False, capped_now=False))
        with patch('improvement_planner.thermal_state', return_value=cool):
            self.assertIsNone(_thermal_hold(self.source))
        throttled = dict(celsius=50.0, throttled=dict(throttled_now=True, capped_now=False))
        with patch('improvement_planner.thermal_state', return_value=throttled):
            self.assertIn('throttled', _thermal_hold(self.source))
        with patch('improvement_planner.thermal_state', side_effect=RuntimeError('boom')):
            self.assertIsNone(_thermal_hold(self.source))

    def test_scheduler_defers_while_hot_without_burning_launches(self):
        with patch('idle_autonomy._thermal_hold', return_value='Idle work waits while 95.0C at/above the 80C limit; later ticks retry automatically.'):
            self.scheduler.tick(self.now)
        self.spawn.assert_not_called()
        self.assertEqual(self.state()['state'], 'waiting_for_idle')
        self.assertEqual(self.state()['runs'], 0)
        self.assertIn('waits while', self.state()['message'])
        self.scheduler.tick(self.now)
        self.spawn.assert_called_once()
        self.assertEqual(self.state()['state'], 'running')

    def test_scheduler_offloads_tests_to_enrolled_worker_when_local_runner_missing(self):
        from autonomy_runtime import RunnerSetupError
        def runner(plan, source):
            if (plan.get('cluster') or {}).get('tests'):
                return 'sha256:' + 'b' * 64
            raise RunnerSetupError('local runner unavailable')
        self.runner_check.side_effect = runner
        inventory = self.source / 'cluster.json'
        inventory.write_text(json.dumps({'workers': [{'id': 'big', 'url': 'https://big.local:8091',
            'token_env': 'GROVE_WORKER_TOKEN_BIG', 'test_image_configured': True}]}))
        with patch.dict(os.environ, {'GROVE_IDLE_TEST_WORKERS': '1'}), \
             patch('idle_autonomy._worker_tests_ready', return_value=True):
            self.scheduler.tick(self.now)
        self.spawn.assert_called_once()
        self.assertEqual(self.spawn.call_args.kwargs['env']['GROVE_IDLE_CLUSTER_TESTS'], str(inventory))
        self.assertEqual(self.state()['state'], 'running')
        self.assertEqual(self.state()['runs'], 1)

    def test_scheduler_needs_runner_setup_without_offload_opt_in(self):
        self.runner_check.side_effect = Exception('no local runner')
        from autonomy_runtime import RunnerSetupError
        self.runner_check.side_effect = RunnerSetupError('local runner unavailable')
        inventory = self.source / 'cluster.json'
        inventory.write_text(json.dumps({'workers': [{'id': 'big', 'url': 'https://big.local:8091',
            'token_env': 'GROVE_WORKER_TOKEN_BIG', 'test_image_configured': True}]}))
        with patch.dict(os.environ, {'GROVE_IDLE_TEST_WORKERS': '0'}), \
             patch('idle_autonomy._worker_tests_ready', return_value=True):
            self.scheduler.tick(self.now)
        self.spawn.assert_not_called()
        self.assertEqual(self.state()['state'], 'needs_runner_setup')

    def test_completed_run_posts_inbox_item_once(self):
        self.scheduler.tick(self.now)
        self.assertEqual(self.state()['state'], 'running')
        self.child.poll.return_value = 0
        self.scheduler.tick(self.now + 60)
        import inbox
        items = inbox.load(self.root)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['kind'], 'idle_run')
        self.assertEqual(items[0]['title'], 'Idle run completed')
        self.assertFalse(items[0]['read'])
        self.scheduler.tick(self.now + 120)
        self.assertEqual(len(inbox.load(self.root)), 1, 're-observing the finished child must not duplicate the item')

    def test_failed_run_posts_inbox_item(self):
        self.scheduler.tick(self.now)
        self.child.poll.return_value = 3
        self.scheduler.tick(self.now + 60)
        import inbox
        items = inbox.load(self.root)
        self.assertEqual(items[0]['title'], 'Idle run failed')
        self.assertIn('exited unsuccessfully', items[0]['detail'])

    def test_runner_setup_posts_one_attention_item_per_day(self):
        from autonomy_runtime import RunnerSetupError
        self.runner_check.side_effect = RunnerSetupError('no docker runner')
        self.scheduler.tick(self.now)
        import inbox
        items = inbox.load(self.root)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['kind'], 'attention')
        self.assertEqual(items[0]['title'], 'Idle work needs a test runner')
        self.scheduler.tick(self.now + 30)
        self.assertEqual(len(inbox.load(self.root)), 1, 'same-day repeats refresh the same item')

    def test_tick_runs_self_maintenance_throttled(self):
        self.scheduler.tick(self.now)
        self_path = self.root / 'improvement' / 'self.json'
        self.assertTrue(self_path.is_file(), 'first tick should run self-maintenance')
        import self_state
        stamp = self_state.load(self.root)['meta'].get('last_maintenance')
        self.assertEqual(stamp, self.now)
        self.child.poll.return_value = 0
        self.scheduler.tick(self.now + 60)
        stamp = self_state.load(self.root)['meta'].get('last_maintenance')
        self.assertEqual(stamp, self.now, 'within-throttle ticks must not re-run maintenance')

    def test_missing_runner_is_visible_cached_and_does_not_consume_budget(self):
        from autonomy_runtime import RunnerSetupError
        self.runner_check.side_effect=RunnerSetupError('Configured local test image is unavailable')
        self.scheduler.tick(self.now)
        self.spawn.assert_not_called()
        self.assertEqual(self.state()['state'],'needs_runner_setup')
        self.assertEqual(self.state()['runs'],0)
        self.assertEqual(self.state()['retry_after'],self.now+60)
        self.assertIn('test image',self.state()['message'])
        self.scheduler.tick(self.now+15)
        self.runner_check.assert_called_once()
        self.assertEqual(self.state()['retry_after'],self.now+60)
        self.runner_check.side_effect=None
        self.scheduler.tick(self.now+60)
        self.assertEqual(self.runner_check.call_count,2)
        self.spawn.assert_called_once()
        self.assertEqual(self.state()['runs'],1)

    def test_static_selected_checkpoint_skips_docker_even_with_a_mixed_backlog(self):
        from autonomy_control import update_control
        from cluster_setup import private_json
        from autonomy_checkpoint import Checkpoint, fingerprint
        from autonomy_settings import goal_plan
        (self.source/'README.md').write_text('# README\n')
        self.plan['autonomous_planner']=True
        self.plan['tasks'].append(dict(goal='Review documentation',targets=['README.md'],task_type='documentation'))
        (self.source/'improvement.json').write_text(json.dumps(self.plan))
        self.settings=save(self.root,dict(self.settings,goals=defaults(self.plan)['goals']),self.plan)
        scoped=goal_plan(self.plan,self.settings)
        task=scoped['tasks'][1]
        day=datetime.fromtimestamp(self.now,timezone.utc).date().isoformat();identifier=day+'-'+'a'*12
        folder=self.root/'improvement'/identifier;folder.mkdir(parents=True)
        journal=Checkpoint(folder,identifier,fingerprint(self.source,task,scoped));journal.run('baseline',lambda:{'status':0})
        report=dict(day=day,experiment_id=identifier,state='paused',task_id=task_id(task),configured_task_id=task['configured_task_id'],
                    owner_goal=task['owner_goal'],goal=task['goal'])
        private_json(folder/'report.json',report);private_json(self.root/'improvement'/'latest.json',report)
        update_control(self.root/'improvement',paused=False)
        self.scheduler.tick(self.now)
        self.spawn.assert_called_once();self.runner_check.assert_not_called()

    def test_runner_is_not_checked_when_owner_or_model_setup_blocks_work(self):
        self.settings['enabled']=False
        self.settings=save(self.root,self.settings,self.plan)
        self.scheduler.tick(self.now)
        self.runner_check.assert_not_called()
        self.settings['enabled']=True
        self.settings=save(self.root,self.settings,self.plan)
        self.plan['model']='missing'
        (self.source/'improvement.json').write_text(json.dumps(self.plan))
        self.scheduler.tick(self.now)
        self.runner_check.assert_not_called()

    def test_missing_activity_marker_fails_closed_without_burning_budget(self):
        (self.root/'improvement/user-activity.json').unlink()
        self.scheduler.tick(self.now)
        self.spawn.assert_not_called()
        self.assertEqual(self.state()['state'],'activity_unavailable')
        self.assertEqual(self.state()['runs'],0)
        note_activity(self.root,self.now-301)
        self.scheduler.tick(self.now)
        self.spawn.assert_called_once()

    @unittest.skipIf(os.name=='nt','symlink checks require POSIX permissions')
    def test_idle_policy_symlink_is_not_read(self):
        from autonomy_control import IdleYielded
        policy=self.root/'autonomy-settings.json'
        outside=self.root/'outside-settings.json';outside.write_text(policy.read_text())
        policy.unlink();policy.symlink_to(outside)
        with patch.dict(os.environ,GROVE_IDLE_RUN='1'):
            with self.assertRaises(IdleYielded) as caught:
                idle_checkpoint(self.root/'improvement')
        self.assertEqual(caught.exception.reason,'activity_unavailable')
        self.scheduler.tick(self.now)
        self.assertEqual(self.state()['state'],'configuration_error')
        self.assertIn('symlink',self.state()['message'])
        self.runner_check.assert_not_called();self.spawn.assert_not_called()

    @unittest.skipIf(os.name=='nt','symlink checks require POSIX permissions')
    def test_activity_symlink_is_not_read_and_explicit_activity_repairs_it(self):
        marker=self.root/'improvement/user-activity.json'
        outside=self.root/'outside.json';outside.write_text('{"time":1}')
        marker.unlink();marker.symlink_to(outside)
        self.scheduler.tick(self.now)
        self.assertEqual(self.state()['state'],'activity_unavailable')
        self.spawn.assert_not_called()
        note_activity(self.root,self.now)
        self.assertFalse(marker.is_symlink())
        self.assertEqual(outside.read_text(),'{"time":1}')
        self.assertEqual(json.loads(marker.read_text())['time'],self.now)

    def test_scheduler_reports_unreadable_owner_control_and_recovers_explicitly(self):
        from autonomy_control import update_control
        state=self.root/'improvement'
        (state/'owner-control.json').write_text('broken')
        self.scheduler.tick(self.now)
        self.assertEqual(self.state()['state'],'owner_control_unavailable')
        self.assertEqual(self.state()['runs'],0)
        self.assertIn('explicitly',self.state()['message'])
        self.runner_check.assert_not_called();self.spawn.assert_not_called()
        update_control(state,paused=False)
        self.scheduler.tick(self.now)
        self.spawn.assert_called_once()

    def test_scheduler_maintenance_pause_race_is_not_a_configuration_error(self):
        from autonomy_runtime import approve_maintenance
        from autonomy_store import ArtifactCache
        state=self.root/'improvement'
        key=ArtifactCache(state).put({},'approved cache')
        with patch('autonomy_runtime.time.time',return_value=self.now), \
             patch('autonomy_runtime.run_maintenance',side_effect=OwnerPaused()) as maintenance:
            approve_maintenance(state,[key],self.now,self.now+60)
            self.scheduler.tick(self.now)
        maintenance.assert_called_once()
        self.assertEqual(self.state()['state'],'owner_paused')
        self.assertEqual(self.state()['runs'],0)
        self.spawn.assert_not_called()

    def test_unknown_reservation_recovers_only_after_grace_and_records_uncertainty(self):
        from cluster_setup import private_json
        day=datetime.fromtimestamp(self.now,timezone.utc).date().isoformat()
        private_json(self.scheduler.state,dict(day=day,runs=1,state='running',launched=self.now-1801,
                                              owner_pid=-1,last_exit_code=9))
        self.scheduler.tick(self.now)
        self.spawn.assert_called_once()
        self.assertEqual(self.state()['state'],'running')
        self.assertEqual(self.state()['last_exit_state'],'interrupted')
        self.assertNotIn('last_exit_code',self.state())
        self.assertEqual(self.state()['runs'],2)

    def test_process_group_fallback_terminates_only_the_owned_child(self):
        import subprocess
        self.scheduler.tick(self.now)
        self.child.wait.side_effect=[subprocess.TimeoutExpired('child',2),-9]
        with patch('idle_autonomy.os.killpg',None):
            self.assertEqual(self.scheduler.stop_job(),-9)
        self.child.terminate.assert_called_once()
        self.child.kill.assert_called_once()
        self.assertIsNone(self.scheduler.process)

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

    def test_idle_yield_preserves_evidence_without_penalizing_model_and_manual_retry_is_fresh(self):
        from autonomy_store import Store
        state=self.root/'improvement'
        plan=dict(self.plan,_idle_run=True)
        day=datetime.fromtimestamp(self.now,timezone.utc)
        def draft(*args):
            note_activity(self.root,self.now)
            return {'a.py':'x = 2\n'}
        drafter=Mock(side_effect=draft);drafter.model='configured'
        test=Mock(return_value={'status':0,'output':'baseline evidence'})
        with patch.dict(os.environ,GROVE_IDLE_RUN='1'), patch('idle_autonomy.time.time',return_value=self.now):
            first=experiment(self.source,state,plan,drafter,test,now=day)
        self.assertEqual(first['state'],'yielded');self.assertEqual(first['stop_reason'],'waiting_for_idle')
        self.assertIn('dashboard activity',first['message']);self.assertNotIn('error',first)
        self.assertEqual(first['baseline']['output'],'baseline evidence');self.assertEqual(test.call_count,1)
        self.assertEqual(first['events'][-1]['stage'],'complete')
        self.assertIn('Dashboard activity',first['current_summary']['evidence'])
        self.assertNotIn('owner paused',first['current_summary']['evidence'])
        self.assertEqual((Path(first['workspace'])/'a.py').read_text(),'x = 1\n')
        self.assertEqual((self.source/'a.py').read_text(),'x = 1\n')
        old=Path(first['workspace']).parent/'report.json'
        self.assertEqual(json.loads(old.read_text()),first)
        self.assertEqual(json.loads((state/'latest.json').read_text()),first)
        self.assertEqual(Store(state,readonly=True).rows('model-measurement'),[])
        with patch.dict(os.environ,GROVE_IDLE_RUN='0'):
            second=experiment(self.source,state,self.plan,Mock(return_value={'a.py':'x = 3\n'}),
                              Mock(return_value={'status':0}),now=day)
        self.assertEqual(second['state'],'awaiting_review')
        self.assertNotEqual(second['workspace'],first['workspace'])
        self.assertEqual(json.loads(old.read_text()),first)
