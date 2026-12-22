"""Bounded structured training progress and lightweight Studio status."""
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from studio import Studio
from training_progress import LIMIT, ProgressOutput, read_progress


class TrainingProgress(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory(); self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.path = self.root / 'training-progress.json'

    def test_partial_writes_forward_unchanged_and_publish_bounded_history(self):
        output = StringIO(); progress = ProgressOutput(output, self.path)
        progress.write('step 1: training ')
        self.assertFalse(self.path.exists())
        progress.write('loss 2.5000 validation loss 2.3000 (best)\n')
        self.assertEqual(read_progress(self.path)[1:], ([[1,2.5]], [[1,2.3]]))
        for step in range(2, 160):
            progress.write(f'step {step}: training loss 1.2000 validation loss 1.1000\n')
        progress.write('Early stopping at step 159: validation did not improve\n')
        last, losses, validation = read_progress(self.path)
        self.assertTrue(last.startswith('Early stopping'))
        self.assertEqual(len(losses), 100); self.assertEqual(len(validation), 100)
        self.assertEqual(losses[-1], [159,1.2])
        self.assertLess(self.path.stat().st_size, LIMIT)
        self.assertIn('step 1: training loss', output.getvalue())
        self.assertFalse(list(self.root.glob('.progress-*')))

    def test_bad_or_oversized_snapshots_are_rejected(self):
        for data in ('x'*(LIMIT+1), '{}', '{"version":1,"last":"ok","losses":[[1,NaN]],"validation":[]}'):
            self.path.write_text(data)
            with self.subTest(data=data[:40]), self.assertRaises(ValueError):
                read_progress(self.path)

    def test_optional_progress_write_failure_does_not_interrupt_stdout(self):
        output = StringIO(); progress = ProgressOutput(output, self.root/'missing'/'progress.json')
        with self.assertWarns(UserWarning):
            progress.write('step 1: training loss 2.0000\n')
        progress.write('step 2: training loss 1.0000\n')
        self.assertTrue(progress.disabled)
        self.assertIn('step 2', output.getvalue())

    def test_studio_prefers_snapshot_and_does_not_parse_log(self):
        studio = Studio(self.root, dict(models={}, profiles={}))
        studio.log.write_text('old training log\n')
        ProgressOutput(StringIO(), self.path).write('step 8: training loss 1.5000\n')
        with patch.object(studio, '_log_status', side_effect=AssertionError('Should not parse log')):
            first = studio._progress_status(); first[1].append([99,99])
            self.assertEqual(studio._progress_status()[1], [[8,1.5]])

    def test_newer_error_log_and_invalid_progress_fall_back(self):
        studio = Studio(self.root, dict(models={}, profiles={}))
        studio.log.write_text('step 1: training loss 2.0000\n')
        ProgressOutput(StringIO(), self.path).write('step 1: training loss 2.0000\n')
        studio.log.write_text('step 1: training loss 2.0000\nTraining failed\n')
        os.utime(studio.log, ns=(self.path.stat().st_mtime_ns+1000000,)*2)
        self.assertEqual(studio._progress_status()[0], 'Training failed')
        self.path.write_text('not json')
        self.assertEqual(studio._progress_status()[0], 'Training failed')

    def test_light_status_skips_inventory_lineage_and_progress(self):
        studio = Studio(self.root, dict(models={}, profiles={}))
        with patch.object(studio, '_training_locked', return_value=True), \
             patch.object(studio, 'records', side_effect=AssertionError('lineage')), \
             patch.object(studio, '_versions', side_effect=AssertionError('inventory')), \
             patch.object(studio, '_progress_status', side_effect=AssertionError('progress')), \
             patch.object(studio, 'recover', side_effect=AssertionError('running recovery')):
            data = studio.status(details=False)
        self.assertTrue(data['running']); self.assertFalse(data['details'])
        self.assertNotIn('records', data); self.assertNotIn('losses', data)

    def test_http_light_status_is_opt_in_and_legacy_route_keeps_details(self):
        import dashboard
        for path in ('/status', '/status?details=0'):
            handler = object.__new__(dashboard.Handler); handler.path = path
            handler.reply = lambda data: data
            studio = Mock(root=self.root); studio.status.return_value = {'running': False}
            with patch.object(dashboard, 'args', SimpleNamespace(preview=True), create=True), \
                 patch.object(dashboard, 'studio', studio, create=True), \
                 patch.object(dashboard, 'cfg', dict(models={},profiles={'Default':''}), create=True), \
                 patch.object(dashboard, 'status', return_value={}):
                self.assertIn('studio', handler.get_authorized())
            if path.endswith('=0'): studio.status.assert_called_once_with(details=False)
            else: studio.status.assert_called_once_with()

    def test_real_studio_wrapper_preserves_output_and_publishes_metrics(self):
        corpus = self.root/'corpus.txt'; corpus.write_text('abc abc abc abc abc')
        output = self.root/'model.npz'; marker = self.root/'Run-1.done'
        result = subprocess.run([sys.executable, '-B', 'studio_train.py', str(marker),
                                 str(corpus), str(output), '--steps','2','--width','8',
                                 '--context','4','--heads','2'],
                                env=dict(os.environ,OPENBLAS_NUM_THREADS='1'),
                                text=True,capture_output=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertTrue(output.exists()); self.assertTrue(marker.exists())
        self.assertEqual(read_progress(self.path)[1][-1][0],2)
        self.assertIn('step 2: training loss',result.stdout)


if __name__ == '__main__':
    unittest.main()
