"""Malformed native replies invalidate the worker, not the next request."""
import struct
import unittest
from unittest.mock import Mock

from worker import Worker


class WorkerProtocol(unittest.TestCase):
    def worker(self, frame):
        worker=object.__new__(Worker)
        worker.count=2;worker.closed=False;worker.token_probability=.8
        worker._write=Mock();worker._read=Mock(return_value=frame)
        def close():worker.closed=True
        worker.close=Mock(side_effect=close)
        return worker

    def test_valid_text_and_statistics_frames(self):
        for frame, answer, probability in [('+hello','hello',None), ('+','',None),
                                           ('=0.250000\nhello','hello',.25),
                                           ('=1\nanswer\nmore','answer\nmore',1),
                                           ('=0\n','',0), ('=-1.000000\n','',None)]:
            with self.subTest(frame=frame):
                worker=self.worker(frame)
                self.assertEqual(worker.generate('prompt',2),'prompt'+answer)
                self.assertEqual(worker.token_probability,probability)
                worker.close.assert_not_called()
                worker._write.assert_called_once_with(struct.pack('<I',6)+b'prompt')

    def test_malformed_frames_close_and_clear_previous_statistics(self):
        for frame in ('', '?answer', '=not-a-number\nanswer', '=0.5', '=NaN\nanswer',
                      '=Infinity\nanswer', '=1e999\nanswer', '=-0.5\nanswer', '=1.01\nanswer'):
            with self.subTest(frame=frame):
                worker=self.worker(frame)
                with self.assertRaises(ValueError):worker.generate('prompt',2)
                worker.close.assert_called_once()
                self.assertTrue(worker.closed);self.assertIsNone(worker.token_probability)
                with self.assertRaisesRegex(RuntimeError,'stopped'):worker.generate('again',2)
                self.assertEqual(worker._read.call_count,1)

    def test_complete_application_error_is_not_a_protocol_failure(self):
        worker=self.worker('-Unsupported request')
        with self.assertRaisesRegex(ValueError,'Unsupported request'):worker.generate('prompt',2)
        self.assertIsNone(worker.token_probability);worker.close.assert_not_called()
        worker._read.return_value='+recovered'
        self.assertEqual(worker.generate('next',2),'nextrecovered')

    def test_transport_failures_close_worker_and_clear_statistics(self):
        for error in (OSError('pipe'),TimeoutError('timeout'),RuntimeError('incomplete'),
                      UnicodeDecodeError('utf8',b'\xff',0,1,'bad byte')):
            with self.subTest(error=type(error).__name__):
                worker=self.worker('unused');worker._read.side_effect=error
                with self.assertRaises(type(error)):worker.generate('prompt',2)
                worker.close.assert_called_once();self.assertIsNone(worker.token_probability)

    def test_invalid_request_length_does_not_touch_transport(self):
        worker=self.worker('+answer')
        with self.assertRaises(ValueError):worker.generate('prompt',3)
        worker._write.assert_not_called();worker.close.assert_not_called()


if __name__ == '__main__':
    unittest.main()
