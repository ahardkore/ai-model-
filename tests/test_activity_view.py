"""Activity reports are read-only, bounded and never exposed in shared preview."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from activity_view import snapshot


class Activity(unittest.TestCase):
    def test_snapshot_includes_doctor_summary(self):
        with TemporaryDirectory() as folder:
            root = Path(folder); (root / 'improvement').mkdir()
            result = snapshot(root)
            self.assertIn('doctor', result)
            self.assertTrue(result['doctor']['payload_complete'])
            self.assertIsInstance(result['doctor']['recommendations'], list)
            self.assertEqual(result['inbox'], {'items': [], 'unread': 0})
            self.assertIn('self_state', result)
            self.assertFalse(result['self_state']['exists'])
            self.assertEqual(result['self_state']['repairs'], [])

    def test_initial_and_malformed_states(self):
        with TemporaryDirectory() as folder:
            root=Path(folder);(root/'improvement').mkdir()
            self.assertEqual(snapshot(root)['state'],'not_started')
            for value in ('[]','broken', 'x'*(1024*1024+1)):
                (root/'improvement/latest.json').write_text(value)
                self.assertEqual(snapshot(root)['state'],'unavailable')
            if os.name != 'nt':
                (root/'improvement/latest.json').unlink()
                (root/'outside').write_text(json.dumps(dict(state='running')))
                (root/'improvement/latest.json').symlink_to(root/'outside')
                self.assertEqual(snapshot(root)['state'],'unavailable')

    def test_display_fields_and_event_bound(self):
        with TemporaryDirectory() as folder:
            root=Path(folder);(root/'improvement').mkdir()
            (root/'improvement/latest.json').write_text(json.dumps(dict(state='running',secret='omit',events=[{'title':str(i)} for i in range(90)])))
            result=snapshot(root)
            self.assertNotIn('secret',result)
            self.assertEqual(len(result['events']),80)
            self.assertEqual(result['events'][0]['title'],'10')

    def test_model_recovery_and_scheduler_messages_are_explicit(self):
        from cluster_setup import private_json
        with TemporaryDirectory() as folder:
            root=Path(folder);state=root/'improvement';state.mkdir()
            private_json(state/'latest.json',dict(state='interrupted',model='configured',task_kind='research',
                recovered_at='2026-12-23T01:00:00Z',message='Evidence retained.',source_changed_during_run=False))
            private_json(state/'idle-scheduler.json',dict(state='launch_failed',runs=1,message='Could not start',retry_after=123))
            result=snapshot(root)
            self.assertEqual(result['model'],'configured')
            self.assertEqual(result['task_kind'],'research')
            self.assertEqual(result['recovered_at'],'2026-12-23T01:00:00Z')
            self.assertEqual(result['message'],'Evidence retained.')
            self.assertFalse(result['source_changed_during_run'])
            self.assertEqual(result['scheduler']['message'],'Could not start')

    def test_known_model_profile_is_allowlisted_without_revealing_extra_fields(self):
        from cluster_setup import private_json
        with TemporaryDirectory() as folder:
            root=Path(folder);state=root/'improvement'
            profile=dict(coding='specialized',min_memory_bytes=8589934592,context_tokens=32768,autonomy_coding=True,secret='omit')
            private_json(state/'latest.json',dict(state='awaiting_review',model='configured',model_profile=profile))
            result=snapshot(root)
            self.assertEqual(result['model_profile'],{key:value for key,value in profile.items() if key!='secret'})
            for invalid in (None,[],{'coding':'private','min_memory_bytes':True,'context_tokens':-1,'autonomy_coding':'true'}):
                private_json(state/'latest.json',dict(state='awaiting_review',model='configured',model_profile=invalid))
                self.assertNotIn('model_profile',snapshot(root))

    def test_growth_and_proposal_are_bounded_and_read_only(self):
        from autonomy_store import Store
        from growth_benchmark import DETERMINISTIC
        with TemporaryDirectory() as folder:
            root=Path(folder);state=root/'improvement';state.mkdir()
            identifier='2026-12-22-'+'a'*12
            (state/'latest.json').write_text(json.dumps(dict(state='awaiting_review',experiment_id=identifier,events=[])))
            store=Store(state)
            store.put('proposal',identifier,dict(state='published',url='https://github.com/owner/repo/pull/1',secret='omit'))
            store.put('growth-latest',DETERMINISTIC,dict(schema=1,suite=DETERMINISTIC,model=None,passed=17,total=17,failed=0,cases=[{'id':'private','status':'pass'}]))
            result=snapshot(root)
            self.assertEqual(result['proposal']['url'],'https://github.com/owner/repo/pull/1')
            self.assertNotIn('secret',result['proposal'])
            self.assertEqual(result['growth']['deterministic']['passed'],17)
            self.assertNotIn('cases',result['growth']['deterministic'])

    def test_skill_growth_is_visible_without_exposing_raw_evidence(self):
        from skill_growth import learn
        with TemporaryDirectory() as folder:
            root=Path(folder);state=root/'improvement'
            learn(state,dict(experiment_id='2026-12-20-'+'a'*12,day='2026-12-20',state='no_reproduction',error='private output'))
            data=snapshot(root)
            self.assertEqual(data['skills']['fixed'],677);self.assertEqual(data['skills']['coding_fixed'],173);self.assertEqual(data['skills']['reasoning_fixed'],300);self.assertEqual(data['skills']['writing_fixed'],90);self.assertEqual(data['skills']['research_fixed'],90);self.assertEqual(data['skills']['self_maintenance_fixed'],24);self.assertEqual(data['skills']['proposed'],1)
            self.assertEqual(data['skills']['skills'][0]['id'],'learned-reproduction-first')
            self.assertNotIn('private output',json.dumps(data))

    def test_scheduler_and_stale_running_report_are_visible_without_modifying_evidence(self):
        import file_locks as fcntl
        from cluster_setup import private_json
        with TemporaryDirectory() as folder:
            root=Path(folder);state=root/'improvement';state.mkdir()
            report=dict(state='running',events=[])
            private_json(state/'latest.json',report)
            private_json(state/'idle-scheduler.json',dict(state='waiting_for_idle',runs=1,last_exit_state='failed',last_exit_code=2))
            with (state/'active.lock').open('a') as lock:
                fcntl.flock(lock,fcntl.LOCK_EX)
                result=snapshot(root)
                self.assertEqual(result['state'],'running')
                self.assertEqual(result['scheduler']['last_exit_code'],2)
            result=snapshot(root)
            self.assertEqual(result['state'],'interrupted')
            self.assertIn('evidence is retained',result['message'])
            self.assertEqual(json.loads((state/'latest.json').read_text()),report)

    def test_yield_reasons_are_exposed_without_claiming_an_owner_pause(self):
        from cluster_setup import private_json
        with TemporaryDirectory() as folder:
            root=Path(folder);state=root/'improvement'
            report=dict(state='yielded',stop_reason='disabled',message='Idle work was disabled.',events=[])
            private_json(state/'latest.json',report)
            result=snapshot(root)
            self.assertEqual(result['state'],'yielded');self.assertEqual(result['stop_reason'],'disabled')
            self.assertEqual(result['message'],'Idle work was disabled.')
            private_json(state/'latest.json',dict(state='yielded',stop_reason='x'*100,events=[]))
            self.assertEqual(len(snapshot(root)['stop_reason']),60)

    def test_legacy_idle_pause_is_corrected_for_display_without_rewriting_evidence(self):
        from cluster_setup import private_json
        messages=('Idle work yielded to user activity or disabled settings.',
                  'Idle work yielded because inactivity could not be confirmed.')
        with TemporaryDirectory() as folder:
            root=Path(folder);state=root/'improvement'
            for message in messages:
                report=dict(state='paused',error=message,current_step='Experiment: paused',
                            current_summary={'action':'Experiment: paused','evidence':'The owner paused autonomous work.'},
                            events=[{'stage':'complete','title':'Experiment: paused','detail':message,
                                     'summary':{'action':'Experiment: paused','evidence':'The owner paused autonomous work.'}}])
                private_json(state/'latest.json',report)
                result=snapshot(root)
                self.assertEqual(result['state'],'yielded');self.assertEqual(result['stop_reason'],'idle_conditions')
                self.assertEqual(result['current_step'],'Experiment: yielded')
                self.assertIn('older report',result['current_summary']['evidence'])
                self.assertNotIn('owner paused',result['events'][0]['summary']['evidence'])
                self.assertEqual(result['events'][0]['title'],'Experiment: yielded')
                self.assertEqual(json.loads((state/'latest.json').read_text()),report)
            private_json(state/'latest.json',dict(state='paused',error='Paused by owner; no further autonomous step was started.',events=[]))
            self.assertEqual(snapshot(root)['state'],'paused')

    def test_autonomous_decisions_are_bounded_and_safe_for_display(self):
        from cluster_setup import private_json
        with TemporaryDirectory() as folder:
            root=Path(folder);state=root/'improvement'
            private_json(state/'latest.json',dict(state='runner_error',decision=dict(action='stop',reason='candidate_runner_error',
                guidance='Inspect Docker.',baseline={'kind':'passed','status':0},
                candidate={'kind':'runner_error','status':125,'evidence':['x'*1000],'secret':'omit'},secret='omit')))
            result=snapshot(root)
            self.assertEqual(result['decision']['action'],'stop')
            self.assertEqual(result['decision']['candidate']['kind'],'runner_error')
            self.assertEqual(len(result['decision']['candidate']['evidence'][0]),240)
            self.assertNotIn('secret',result['decision']);self.assertNotIn('secret',result['decision']['candidate'])

    def test_preview_never_reads_local_reports(self):
        with patch('activity_view.Path.open',side_effect=AssertionError('must not read')):
            self.assertEqual(snapshot('/unused',preview=True)['state'],'disabled')


class RecordedEvents(unittest.TestCase):
    def test_live_phases_are_written_before_tools_run(self):
        from datetime import datetime, timezone
        from daily_improvement import experiment
        with TemporaryDirectory() as folder:
            source=Path(folder)/'source';source.mkdir()
            (source/'app.py').write_text('x = 1\n')
            state=Path(folder)/'state'
            phases=[]
            def run(workspace):
                report=json.loads((state/'latest.json').read_text())
                phases.append(report['events'][-1]['stage'])
                return dict(status=0,output='OK',command=['docker','run','test-image'])
            report=experiment(source,state,{'tasks':[{'goal':'Improve app','targets':['app.py']}]},
                lambda *args:{'app.py':'x = 2\n'},run,datetime(2026,12,22,tzinfo=timezone.utc))
            self.assertEqual(phases,['tool','tool'])
            self.assertEqual(report['events'][-1]['stage'],'complete')
            self.assertEqual(report['current_summary'],report['events'][-1]['summary'])
            self.assertIn('approval',report['current_summary']['next'])
            self.assertTrue(any(row['stage']=='retrieve' for row in report['events']))
            self.assertEqual([row['command'] for row in report['events'] if row.get('command')],
                             [['docker','run','test-image'],['docker','run','test-image']])
