"""Activity reports are read-only, bounded and never exposed in shared preview."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from activity_view import snapshot


class Activity(unittest.TestCase):
    def test_initial_and_malformed_states(self):
        with TemporaryDirectory() as folder:
            root=Path(folder);(root/'improvement').mkdir()
            self.assertEqual(snapshot(root)['state'],'not_started')
            for value in ('[]','broken', 'x'*(1024*1024+1)):
                (root/'improvement/latest.json').write_text(value)
                self.assertEqual(snapshot(root)['state'],'unavailable')

    def test_display_fields_and_event_bound(self):
        with TemporaryDirectory() as folder:
            root=Path(folder);(root/'improvement').mkdir()
            (root/'improvement/latest.json').write_text(json.dumps(dict(state='running',secret='omit',events=[{'title':str(i)} for i in range(90)])))
            result=snapshot(root)
            self.assertNotIn('secret',result)
            self.assertEqual(len(result['events']),80)
            self.assertEqual(result['events'][0]['title'],'10')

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
