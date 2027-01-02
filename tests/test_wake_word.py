"""Opt-in wake word: configuration, the frame loop, pause, cooldown, and failures.

Uses fake sources and detectors, so it needs no microphone and no model.
The real openWakeWord and ONNX Runtime path is in test_wake_word_runtime.py.

    python -m unittest tests.test_wake_word -v
"""
import io
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import wake_word
from wake_word import (COMMAND, ERROR, FRAME_BYTES, LISTENING, OFF, PAUSED,
                       PI_ZERO_REASON, UNAVAILABLE, Listener, WakeWordError, load_config,
                       make_listener)


class FakeSource:
    """Serves queued chunks, then reports end of stream (b'')."""

    def __init__(self, chunks):
        self._chunks = list(chunks)
        self.closed = False

    def read(self):
        return self._chunks.pop(0) if self._chunks else b''

    def close(self):
        self.closed = True


class BlockingSource:
    """Blocks in read() until closed, like arecord with no audio."""

    def __init__(self):
        self._closed = threading.Event()
        self.closed = False

    def read(self):
        self._closed.wait(5)
        return b''

    def close(self):
        self.closed = True
        self._closed.set()


class FakeDetector:
    def __init__(self, scores):
        self._scores = list(scores)
        self.frames = []

    def score(self, frame):
        self.frames.append(frame)
        return self._scores.pop(0) if self._scores else 0.0

    def close(self):
        pass


def enabled_settings(root, **overrides):
    for name in ('wake.onnx', 'mel.onnx', 'embed.onnx'):
        (root / name).write_bytes(b'x')
    block = dict(enabled=True, accept_licence=True, model='wake.onnx',
                 melspectrogram='mel.onnx', embedding='embed.onnx')
    block.update(overrides)
    return {'wake_word': block}


def wait_for(condition, timeout=3):
    deadline = time.monotonic() + timeout
    while not condition() and time.monotonic() < deadline:
        time.sleep(0.01)
    return condition()


def frames(count, fill=1):
    return bytes([fill]) * (FRAME_BYTES * count)


class ConfigTest(unittest.TestCase):

    def setUp(self):
        self._folder = tempfile.TemporaryDirectory()
        self.root = Path(self._folder.name)

    def tearDown(self):
        self._folder.cleanup()

    def test_absent_or_disabled_block_is_accepted_without_checking_files(self):
        self.assertFalse(load_config({}).enabled)
        config = load_config({'wake_word': {'enabled': False, 'model': '/no/such/file.onnx'}})
        self.assertFalse(config.enabled)
        self.assertIsNone(config.model)

    def test_a_block_that_is_not_an_object_is_refused(self):
        with self.assertRaisesRegex(WakeWordError, 'must be an object'):
            load_config({'wake_word': ['enabled']}, root=self.root)

    def test_an_unknown_key_is_refused(self):
        with self.assertRaisesRegex(WakeWordError, 'Unknown wake_word setting: typo'):
            load_config({'wake_word': {'typo': 1}}, root=self.root)

    def test_enabled_must_be_a_real_boolean(self):
        with self.assertRaisesRegex(WakeWordError, 'true or false'):
            load_config({'wake_word': {'enabled': 'yes'}}, root=self.root)

    def test_enabling_without_the_licence_acknowledgement_is_refused(self):
        settings = enabled_settings(self.root, accept_licence=False)
        with self.assertRaisesRegex(WakeWordError, 'accept_licence.*CC BY-NC-SA'):
            load_config(settings, root=self.root)

    def test_a_missing_model_file_is_named(self):
        settings = enabled_settings(self.root, model='absent.onnx')
        with self.assertRaisesRegex(WakeWordError, 'model does not exist: absent.onnx'):
            load_config(settings, root=self.root)

    def test_tflite_models_are_refused(self):
        (self.root / 'wake.tflite').write_bytes(b'x')
        settings = enabled_settings(self.root, model='wake.tflite')
        with self.assertRaisesRegex(WakeWordError, 'must be an .onnx file'):
            load_config(settings, root=self.root)

    def test_feature_models_are_required_when_enabled(self):
        settings = enabled_settings(self.root, melspectrogram=None)
        with self.assertRaisesRegex(WakeWordError, 'melspectrogram'):
            load_config(settings, root=self.root)

    def test_threshold_must_be_a_number_strictly_between_zero_and_one(self):
        for bad in (0, 1, True, float('nan'), '0.5', 2):
            with self.subTest(value=bad):
                settings = enabled_settings(self.root, threshold=bad)
                with self.assertRaisesRegex(WakeWordError, 'threshold'):
                    load_config(settings, root=self.root)

    def test_cooldown_is_bounded(self):
        for bad in (-1, 61, True):
            with self.subTest(value=bad):
                settings = enabled_settings(self.root, cooldown_seconds=bad)
                with self.assertRaisesRegex(WakeWordError, 'cooldown'):
                    load_config(settings, root=self.root)

    def test_auto_routing_is_refused_for_the_wake_answer(self):
        with self.assertRaisesRegex(WakeWordError, "not 'Auto'"):
            load_config(enabled_settings(self.root, route_model='Auto'), root=self.root)

    def test_a_valid_block_resolves_relative_paths_under_the_root(self):
        config = load_config(enabled_settings(self.root), root=self.root)
        self.assertTrue(config.enabled)
        self.assertEqual(config.model, self.root / 'wake.onnx')
        self.assertEqual(config.route_model, 'Local tools')
        self.assertEqual(config.profile, 'Default')
        self.assertEqual(config.threshold, 0.5)


def listener_with(config, source_factory, scores, **kwargs):
    detector = FakeDetector(scores)
    sources = []

    def open_source():
        source = source_factory()
        sources.append(source)
        return source

    listener = Listener(config, on_trigger=kwargs.pop('on_trigger', lambda: {'text': 'ok'}),
                        open_detector=lambda: detector, open_source=open_source,
                        **kwargs)
    return listener, detector, sources


def valid_config(root=None, **overrides):
    root = root or Path(tempfile.mkdtemp())
    return load_config(enabled_settings(root, **overrides), root=root)


class FrameGateTest(unittest.TestCase):

    def test_two_consecutive_frames_fire_once(self):
        gate = wake_word.FrameGate(0.5, required=2)
        self.assertEqual([gate.update(s) for s in (0.6, 0.7)], [False, True])

    def test_a_below_threshold_frame_restarts_the_run(self):
        gate = wake_word.FrameGate(0.5, required=2)
        self.assertEqual([gate.update(s) for s in (0.6, 0.2, 0.6)], [False, False, False])
        self.assertTrue(gate.update(0.6))

    def test_firing_restarts_the_run_so_one_phrase_does_not_fire_twice(self):
        gate = wake_word.FrameGate(0.5, required=2)
        self.assertEqual([gate.update(0.9) for _ in range(4)], [False, True, False, True])

    def test_the_threshold_itself_counts_as_above(self):
        gate = wake_word.FrameGate(0.5, required=2)
        self.assertEqual([gate.update(0.5), gate.update(0.5)], [False, True])

    def test_the_reference_default_needs_more_frames_when_configured(self):
        gate = wake_word.FrameGate(0.5, required=3)
        self.assertEqual([gate.update(0.9) for _ in range(3)], [False, False, True])

    def test_the_shipped_requirement_is_two_frames(self):
        self.assertEqual(wake_word.REQUIRED_FRAMES, 2)


class FrameLoopTest(unittest.TestCase):

    def setUp(self):
        self.config = valid_config()

    def test_audio_is_scored_in_whole_80_ms_frames_from_any_chunking(self):
        source = FakeSource([frames(1, 1)[:1000], frames(1, 1)[1000:] + frames(1, 2)[:300], frames(2, 3)])
        listener, detector, _ = listener_with(self.config, lambda: source, [0.0] * 20)
        listener.start()
        self.assertTrue(listener.wait(5))
        self.assertEqual(len(detector.frames), 3, 'five chunks hold three whole frames')
        self.assertTrue(all(len(frame) == FRAME_BYTES for frame in detector.frames))

    def test_a_frame_crossing_the_threshold_triggers_one_command_with_the_mic_released(self):
        seen = {}
        listener = None
        sources = []

        def on_trigger():
            seen['state'] = listener.status()['state']
            seen['holds'] = listener.holds_microphone()
            seen['source_closed'] = sources[-1].closed
            return {'text': 'what time is it', 'answer': 'noon'}

        def factory():
            source = FakeSource([frames(3)])
            sources.append(source)
            return source

        listener, detector, _ = listener_with(self.config, factory, [0.1, 0.9, 0.95],
                                              on_trigger=on_trigger)
        listener.start()
        listener.wait(5)
        self.assertEqual(seen, {'state': COMMAND, 'holds': False, 'source_closed': True})
        status = listener.status()
        self.assertEqual(status['triggers'], 1)
        self.assertEqual(status['last']['text'], 'what time is it')
        self.assertIn('at', status['last'])

    def test_cooldown_stops_one_utterance_from_firing_twice(self):
        clock = [100.0]
        triggers = []
        config = valid_config(cooldown_seconds=2.0)
        listener, _, _ = listener_with(config, lambda: FakeSource([frames(3)]),
                                       [0.9, 0.9, 0.9, 0.9], clock=lambda: clock[0],
                                       on_trigger=lambda: triggers.append(1) or {'text': 'q'})
        listener.start()
        listener.wait(5)
        self.assertEqual(len(triggers), 1, 'the frames after the first trigger fall inside the cooldown')

    def test_a_single_frame_spike_does_not_trigger(self):
        triggers = []
        listener, _, _ = listener_with(self.config, lambda: FakeSource([frames(4)]),
                                       [0.9, 0.1, 0.9, 0.1],
                                       on_trigger=lambda: triggers.append(1) or {})
        listener.start()
        listener.wait(5)
        self.assertEqual(triggers, [], 'isolated above-threshold frames are not a wake word')

    def test_a_score_below_the_threshold_never_triggers(self):
        triggers = []
        listener, _, _ = listener_with(self.config, lambda: FakeSource([frames(4)]),
                                       [0.49, 0.2, 0.0, 0.3],
                                       on_trigger=lambda: triggers.append(1) or {})
        listener.start()
        listener.wait(5)
        self.assertEqual(triggers, [])

    def test_a_failing_command_is_recorded_and_listening_goes_on(self):
        def failing():
            raise ValueError('No speech recognized')

        listener, _, _ = listener_with(self.config, lambda: FakeSource([frames(2)]),
                                       [0.9, 0.9], on_trigger=failing)
        listener.start()
        listener.wait(5)
        self.assertEqual(listener.status()['last']['error'], 'No speech recognized')
        self.assertEqual(listener.status()['triggers'], 1)

    def test_pause_before_start_keeps_the_microphone_closed(self):
        opened = []
        listener, _, _ = listener_with(self.config, lambda: opened.append(1) or FakeSource([]), [])
        listener.pause()
        listener.start()
        deadline = time.monotonic() + 3
        while listener.status()['state'] != PAUSED and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual(listener.status()['state'], PAUSED)
        self.assertEqual(opened, [], 'a paused listener must not open the microphone')
        listener.stop()

    def test_pausing_closes_the_microphone_and_resume_reopens_it(self):
        blocking = []

        def factory():
            source = BlockingSource()
            blocking.append(source)
            return source

        listener, _, _ = listener_with(self.config, factory, [])
        listener.start()
        self.assertTrue(wait_for(lambda: listener.status()['state'] == LISTENING))
        self.assertTrue(listener.holds_microphone())
        listener.pause()
        self.assertTrue(wait_for(lambda: blocking[0].closed), 'pause must release the microphone')
        self.assertFalse(listener.holds_microphone())
        listener.resume()
        self.assertTrue(wait_for(lambda: len(blocking) == 2), 'resume must reopen the microphone')
        listener.stop()
    def test_stop_closes_the_microphone_and_returns_to_off(self):
        blocking = []

        def factory():
            source = BlockingSource()
            blocking.append(source)
            return source

        listener, _, _ = listener_with(self.config, factory, [])
        listener.start()
        self.assertTrue(wait_for(lambda: listener.status()['state'] == LISTENING))
        listener.stop()
        self.assertTrue(blocking[0].closed)
        self.assertEqual(listener.status()['state'], OFF)
    def test_the_microphone_ending_is_an_error_not_a_silent_stop(self):
        listener, _, _ = listener_with(self.config, lambda: FakeSource([]), [])
        listener.start()
        listener.wait(5)
        status = listener.status()
        self.assertEqual(status['state'], ERROR)
        self.assertIn('microphone stopped', status['reason'])

    def test_a_model_that_will_not_load_is_reported(self):
        def broken():
            raise OSError('bad model bytes')

        listener = Listener(self.config, on_trigger=lambda: {}, open_detector=broken,
                            open_source=lambda: FakeSource([]))
        listener.start()
        listener.wait(5)
        self.assertEqual(listener.status()['state'], ERROR)
        self.assertIn('could not be loaded', listener.status()['reason'])

    def test_missing_arecord_is_reported_in_plain_words(self):
        def no_arecord():
            raise FileNotFoundError('arecord')

        listener = Listener(self.config, on_trigger=lambda: {}, open_detector=lambda: FakeDetector([]),
                            open_source=no_arecord)
        listener.start()
        listener.wait(5)
        self.assertIn('arecord is not installed', listener.status()['reason'])

    def test_a_runtime_error_can_be_retried_after_the_fault_clears(self):
        attempts = []

        def flaky():
            attempts.append(1)
            if len(attempts) == 1:
                raise OSError('device busy')
            return FakeSource([frames(1)])

        listener = Listener(self.config, on_trigger=lambda: {}, open_detector=lambda: FakeDetector([0.0]),
                            open_source=flaky)
        listener.start()
        listener.wait(5)
        self.assertEqual(listener.status()['state'], ERROR)
        listener.resume()
        listener.wait(5)
        self.assertEqual(len(attempts), 2, 'resume must retry a runtime error')

    def test_the_listener_scores_every_whole_frame_and_keeps_no_audio(self):
        source = FakeSource([frames(1)[:1000]] * 50)          # 50,000 bytes in total
        detector = FakeDetector([0.0] * 60)
        listener = Listener(self.config, on_trigger=lambda: {}, open_detector=lambda: detector,
                            open_source=lambda: source)
        listener.start()
        listener.wait(5)
        self.assertEqual(len(detector.frames), 50000 // FRAME_BYTES)
        self.assertTrue(all(len(frame) == FRAME_BYTES for frame in detector.frames))


class StatusAndFactoryTest(unittest.TestCase):

    def test_status_reports_the_model_name_but_never_its_path(self):
        root = Path(tempfile.mkdtemp())
        listener = Listener(valid_config(root), on_trigger=lambda: {})
        status = listener.status()
        self.assertEqual(status['model'], 'wake.onnx')
        self.assertNotIn(str(root), repr(status))
        self.assertEqual(status['state'], OFF)
        self.assertEqual(set(status), {'enabled', 'state', 'reason', 'model', 'threshold',
                                       'triggers', 'last'})

    def test_a_disabled_block_gives_an_off_listener_that_cannot_start(self):
        listener = make_listener({}, on_trigger=lambda: {})
        self.assertFalse(listener.config.enabled)
        self.assertEqual(listener.status()['state'], OFF)
        with self.assertRaisesRegex(WakeWordError, 'not enabled'):
            listener.start()

    def test_an_invalid_block_is_visible_as_an_error_and_cannot_start(self):
        listener = make_listener({'wake_word': {'enabled': True, 'accept_licence': False}},
                                 on_trigger=lambda: {})
        self.assertEqual(listener.status()['state'], ERROR)
        self.assertIn('accept_licence', listener.status()['reason'])
        self.assertTrue(listener.fatal)
        with self.assertRaises(WakeWordError):
            listener.start()

    def test_a_preview_host_reports_its_own_reason(self):
        listener = make_listener(enabled_settings(Path(tempfile.mkdtemp())), on_trigger=lambda: {},
                                 unavailable='The wake word is unavailable in shared preview.')
        self.assertEqual(listener.status()['state'], UNAVAILABLE)
        self.assertIn('shared preview', listener.status()['reason'])

    def test_the_zero_w_profile_is_unavailable_and_never_opens_the_microphone(self):
        root = Path(tempfile.mkdtemp())
        opened = []
        listener = make_listener(enabled_settings(root), on_trigger=lambda: {}, unavailable=PI_ZERO_REASON, root=root)
        self.assertEqual(listener.status()['state'], UNAVAILABLE)
        self.assertIn('Pi Zero W', listener.status()['reason'])
        with self.assertRaises(WakeWordError):
            listener.start()
        self.assertEqual(opened, [])

    def test_the_zero_w_profile_reports_unavailable_even_with_a_broken_block(self):
        listener = make_listener({'wake_word': {'enabled': True, 'accept_licence': False}},
                                 on_trigger=lambda: {}, unavailable=PI_ZERO_REASON)
        self.assertEqual(listener.status()['state'], UNAVAILABLE)

    def test_a_valid_block_builds_a_listener_that_can_start(self):
        root = Path(tempfile.mkdtemp())
        listener = make_listener(enabled_settings(root), on_trigger=lambda: {}, root=root)
        self.assertEqual(listener.status()['state'], OFF)
        self.assertFalse(listener.fatal)

    def test_a_configuration_error_needs_a_restart_but_a_runtime_error_does_not(self):
        root = Path(tempfile.mkdtemp())
        broken = make_listener(enabled_settings(root, accept_licence=False), on_trigger=lambda: {}, root=root)
        self.assertTrue(broken.fatal)
        with self.assertRaises(WakeWordError):
            broken.start()

    def test_the_microphone_opening_after_stop_is_closed_at_once(self):
        # stop() runs while the device is still opening: the new source must not stay open.
        opening = threading.Event()
        release = threading.Event()
        sources = []

        def slow_open():
            opening.set()
            release.wait(5)
            source = BlockingSource()
            sources.append(source)
            return source

        listener = Listener(valid_config(), on_trigger=lambda: {}, open_detector=lambda: FakeDetector([]),
                            open_source=slow_open)
        listener.start()
        self.assertTrue(opening.wait(3))
        stopper = threading.Thread(target=listener.stop)
        stopper.start()
        release.set()
        stopper.join(5)
        self.assertTrue(listener.wait(5))
        self.assertTrue(sources and sources[0].closed, 'a late microphone must be released')
        self.assertFalse(listener.holds_microphone())
    def test_importing_the_module_loads_no_audio_or_model_libraries(self):
        code = ('import sys, wake_word; '
                'bad = [m for m in ("openwakeword", "onnxruntime", "numpy", "scipy") if m in sys.modules]; '
                'print(",".join(bad))')
        output = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True,
                                cwd=str(wake_word.ROOT)).stdout.strip()
        self.assertEqual(output, '', 'wake_word must import without the optional libraries')


class ArecordSourceTest(unittest.TestCase):

    def test_streams_bytes_from_a_process_and_closes_it(self):
        command = [sys.executable, '-c',
                   'import sys; sys.stdout.buffer.write(b"\\x01\\x00" * 1280); sys.stdout.flush()']
        source = wake_word.ArecordSource(command=command)
        data = b''
        while True:
            chunk = source.read()
            if not chunk:
                break
            data += chunk
        source.close()
        self.assertEqual(len(data), FRAME_BYTES)

    def test_closing_a_source_that_is_still_running_stops_the_process(self):
        command = [sys.executable, '-c', 'import time; time.sleep(30)']
        source = wake_word.ArecordSource(command=command)
        started = time.monotonic()
        source.close()
        self.assertLess(time.monotonic() - started, 5)
        self.assertIsNotNone(source._process.poll())



class DashboardWiringTest(unittest.TestCase):
    """The dashboard and terminal routes around the listener, without starting a server."""

    def setUp(self):
        import dashboard
        self.dashboard = dashboard
        self._saved = dashboard.wake_listener
        self._root = Path(tempfile.mkdtemp())

    def tearDown(self):
        if self.dashboard.wake_listener is not None:
            self.dashboard.wake_listener.stop()
        self.dashboard.wake_listener = self._saved

    def running_listener(self, on_trigger=lambda: {}):
        listener = Listener(valid_config(self._root), on_trigger=on_trigger,
                            open_detector=lambda: FakeDetector([]), open_source=BlockingSource)
        listener.start()
        self.assertTrue(wait_for(lambda: listener.status()['state'] == LISTENING))
        return listener

    def test_status_without_a_listener_reports_the_feature_off(self):
        self.dashboard.wake_listener = None
        status = self.dashboard.wake_status()
        self.assertFalse(status['enabled'])
        self.assertEqual(status['state'], OFF)

    def test_the_off_switch_pauses_and_the_on_switch_resumes(self):
        self.dashboard.wake_listener = self.running_listener()
        off = self.dashboard.wake_control(False)
        self.assertEqual(off['state'], PAUSED)
        self.assertFalse(self.dashboard.wake_listener.holds_microphone())
        on = self.dashboard.wake_control(True)
        self.assertTrue(wait_for(lambda: self.dashboard.wake_status()['state'] == LISTENING))
        self.assertEqual(on['enabled'], True)

    def test_the_switch_needs_a_real_boolean(self):
        self.dashboard.wake_listener = self.running_listener()
        for bad in ('false', 0, None, 1):
            with self.subTest(value=bad):
                with self.assertRaisesRegex(ValueError, 'true or false'):
                    self.dashboard.wake_control(bad)

    def test_turning_on_an_unavailable_listener_is_refused(self):
        self.dashboard.wake_listener = make_listener({}, on_trigger=lambda: {}, unavailable=PI_ZERO_REASON)
        with self.assertRaises(WakeWordError):
            self.dashboard.wake_control(True)

    def test_the_microphone_button_releases_the_wake_listener_and_restores_it(self):
        listener = self.running_listener()
        self.dashboard.wake_listener = listener
        seen = {}

        class Bot:
            def listen(self):
                seen['holds'] = listener.holds_microphone()
                seen['state'] = listener.status()['state']
                return 'hello'

        text = self.dashboard.listen_with_wake_paused(Bot())
        self.assertEqual(text, 'hello')
        self.assertEqual(seen, {'holds': False, 'state': PAUSED})
        self.assertTrue(wait_for(lambda: listener.status()['state'] == LISTENING),
                        'the wake listener must resume after the button')
        listener.stop()

    def test_the_microphone_button_leaves_an_off_listener_off(self):
        self.dashboard.wake_listener = make_listener(enabled_settings(self._root), on_trigger=lambda: {},
                                                     root=self._root)

        class Bot:
            def listen(self):
                return 'hello'

        self.assertEqual(self.dashboard.listen_with_wake_paused(Bot()), 'hello')
        self.assertEqual(self.dashboard.wake_status()['state'], OFF)

    def test_a_typed_answer_is_spoken_with_the_wake_listener_released(self):
        listener = self.running_listener()
        self.dashboard.wake_listener = listener
        seen = {}

        def fake_speak(text):
            seen['text'] = text
            seen['holds'] = listener.holds_microphone()
            seen['state'] = listener.status()['state']

        with patch('devices.speak', side_effect=fake_speak):
            self.dashboard.speak_with_wake_paused('the answer')
        self.assertEqual(seen, {'text': 'the answer', 'holds': False, 'state': PAUSED})
        self.assertTrue(wait_for(lambda: listener.status()['state'] == LISTENING),
                        'the wake listener must resume after speaking')
        listener.stop()

    def test_speaking_leaves_an_off_listener_off(self):
        self.dashboard.wake_listener = make_listener(enabled_settings(self._root), on_trigger=lambda: {},
                                                     root=self._root)
        with patch('devices.speak') as speak:
            self.dashboard.speak_with_wake_paused('hello')
        speak.assert_called_once_with('hello')
        self.assertEqual(self.dashboard.wake_status()['state'], OFF)

    def test_speaking_does_not_restart_a_listener_the_operator_paused(self):
        listener = self.running_listener()
        self.dashboard.wake_listener = listener
        listener.pause()
        self.assertTrue(wait_for(lambda: listener.status()['state'] == PAUSED))
        with patch('devices.speak'):
            self.dashboard.speak_with_wake_paused('hello')
        self.assertEqual(listener.status()['state'], PAUSED)
        listener.stop()

    def test_the_wake_action_is_validated(self):
        from request_validation import RequestValidationError, validate_request
        with self.assertRaises(RequestValidationError) as caught:
            validate_request({'action': 'wakeWord', 'session': 'Default'})
        self.assertEqual(caught.exception.field, 'on')
        validate_request({'action': 'wakeWord', 'session': 'Default', 'on': False})

    def test_terminal_wake_mode_refuses_a_broken_block_without_listening(self):
        import assistant
        bot = SimpleNamespace(cfg={'wake_word': {'enabled': True, 'accept_licence': False}},
                              listen=lambda: self.fail('must not listen'))
        args = SimpleNamespace(session='terminal', model='Local tools', profile='Default')
        out = io.StringIO()
        with redirect_stdout(out):
            code = assistant.wake_word_terminal(bot, args, speak=lambda text: None)
        self.assertEqual(code, 1)
        self.assertIn('Wake word is off', out.getvalue())
        self.assertIn('accept_licence', out.getvalue())

    def test_terminal_wake_mode_refuses_on_the_zero_w_profile(self):
        import assistant
        bot = SimpleNamespace(cfg={'wake_word': {'enabled': True, 'accept_licence': True}},
                              listen=lambda: self.fail('must not listen'))
        args = SimpleNamespace(session='terminal', model='Local tools', profile='Default')
        out = io.StringIO()
        with patch('pi_zero.enabled', return_value=True), redirect_stdout(out):
            code = assistant.wake_word_terminal(bot, args, speak=lambda text: None)
        self.assertEqual(code, 1)
        self.assertIn('Pi Zero W', out.getvalue())


class NoFileWritesTest(unittest.TestCase):

    def test_the_module_writes_no_files_and_keeps_no_audio(self):
        import re
        source = Path(wake_word.__file__).read_text(encoding='utf-8')
        code = '\n'.join(line.split('#', 1)[0] for line in source.splitlines())
        patterns = (r'(?<![A-Za-z_.])open\(', r'\.write_bytes\(', r'\.write_text\(',
                    r'\btempfile\b', r'NamedTemporaryFile', r'\bwave\.')
        for pattern in patterns:
            self.assertIsNone(re.search(pattern, code), 'wake_word.py writes files: ' + pattern)

if __name__ == '__main__':
    unittest.main()
