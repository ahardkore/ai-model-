"""Portable regressions for low-CPU defaults and bounded validation work."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import math
import os
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import cpu_policy
import devices
import grove_ollama
from studio import Studio


class LowCpu(unittest.TestCase):
    def test_cpu_policy_honors_affinity_and_quotas(self):
        for quota, expected in [('max 100000',3),('100000 100000',1),('250000 100000',2),('invalid',3)]:
            with self.subTest(quota=quota),patch('cpu_policy.os.cpu_count',return_value=8), \
                 patch('cpu_policy.os.sched_getaffinity',return_value={0,1,2}), \
                 patch('pathlib.Path.read_text',return_value=quota):
                self.assertEqual(cpu_policy.available_cpus(),expected)
        with patch('cpu_policy.os.cpu_count',return_value=None), \
             patch('cpu_policy.os.sched_getaffinity',side_effect=OSError('restricted')), \
             patch('pathlib.Path.read_text',side_effect=OSError('no cgroup')):
            self.assertEqual(cpu_policy.available_cpus(),1)

    def test_threads_are_conservative_overridable_and_bounded(self):
        for cores in (1,2,4,8):
            with patch('cpu_policy.available_cpus',return_value=cores):
                with patch.dict(os.environ,{},clear=True):
                    self.assertEqual(cpu_policy.inference_threads(),min(2,max(1,cores-1)))
                with patch.dict(os.environ,{'GROVE_INFERENCE_THREADS':'4'},clear=True):
                    self.assertEqual(cpu_policy.inference_threads(),min(4,cores))
                for invalid in ('0','-1','65','oops'):
                    with patch.dict(os.environ,{'GROVE_INFERENCE_THREADS':invalid},clear=True):
                        self.assertEqual(cpu_policy.inference_threads(),min(2,max(1,cores-1)))

    def test_speech_model_is_reused_but_recognition_state_is_not(self):
        # The Pi Zero W profile sets GROVE_SPEECH_CACHE=0; this case tests the
        # caching path, so request it explicitly rather than assuming a default.
        cache=patch.dict(os.environ,{'GROVE_SPEECH_CACHE':'1'});cache.start();self.addCleanup(cache.stop)
        devices.release_speech_model();self.addCleanup(devices.release_speech_model)
        model=Mock(side_effect=lambda path:object())
        recognizer=Mock(side_effect=lambda *args:SimpleNamespace(AcceptWaveform=lambda data:None,FinalResult=lambda:'{"text":"hello"}'))
        with patch.dict('sys.modules',vosk=SimpleNamespace(Model=model,KaldiRecognizer=recognizer)), \
             patch('devices.run',return_value=SimpleNamespace(stdout=bytes(640))):
            self.assertEqual(devices.listen('/models/voice',1),'hello')
            self.assertEqual(devices.listen('/models/voice',1),'hello')
            self.assertEqual(model.call_count,1)
            self.assertEqual(recognizer.call_count,2)
            self.assertIs(recognizer.call_args_list[0].args[0],recognizer.call_args_list[1].args[0])
            devices.listen('/models/other',1)
            self.assertEqual(devices._speech_model.cache_info().currsize,1)
            devices.release_speech_model();devices.listen('/models/other',1)
            self.assertEqual(model.call_count,3)

    def test_validation_caps_actual_forward_work_and_spans_holdout(self):
        import numpy as np
        import tiny
        ids=np.arange(513)%3
        starts=[];targets=[]
        def forward(weights,tokens,**kwargs):
            starts.append((tokens.ctypes.data-ids.ctypes.data)//ids.itemsize)
            targets.append(len(tokens))
            return np.zeros((len(tokens),3))
        with patch('tiny.forward',side_effect=forward):
            full=tiny.evaluate({'P':np.zeros((16,1))},ids,1)
            self.assertEqual(len(starts),32);self.assertEqual(sum(targets),512)
            starts.clear();targets.clear()
            sample=tiny.evaluate({'P':np.zeros((16,1))},ids,1,max_tokens=64)
            self.assertEqual(len(starts),4);self.assertLessEqual(sum(targets),64)
            self.assertEqual(starts[0],0);self.assertEqual(starts[-1],496)
        self.assertAlmostEqual(full,math.log(3));self.assertAlmostEqual(sample,full)

    def test_masked_validation_keeps_response_only_weighting(self):
        import numpy as np
        from tiny import evaluate
        ids=np.arange(513)%3
        mask=np.zeros(513,dtype=bool);mask[1::2]=True
        with patch('tiny.forward',side_effect=lambda w,tokens,**kw:np.zeros((len(tokens),3))):
            self.assertAlmostEqual(evaluate({'P':np.zeros((16,1))},ids,1,mask,max_tokens=64),math.log(3))
            with self.assertRaisesRegex(ValueError,'No validation targets'):
                evaluate({'P':np.zeros((16,1))},ids,1,np.zeros(513,dtype=bool),max_tokens=64)

    def test_validation_budget_reaches_trainer_and_lineage(self):
        with tempfile.TemporaryDirectory() as folder:
            studio=Studio(folder,dict(models={},profiles={}))
            req=dict(action='train',steps=2,width=8,heads=2,layers=1,context=4,merges=0,
                     content='abc abc',validation='cab cab',validation_tokens=128)
            with patch('studio.subprocess.Popen') as launch:
                studio.action(req)
            command=launch.call_args.args[0]
            self.assertEqual(command[command.index('--validation-tokens')+1],'128')
            self.assertEqual(studio.metadata['validation_tokens'],128)

    def test_managed_ollama_limits_model_residency_but_respects_overrides(self):
        with tempfile.TemporaryDirectory() as folder:
            exe=Path(folder)/'ollama';exe.write_text('');exe.chmod(0o700)
            for overrides in ({},{'OLLAMA_NUM_PARALLEL':'2','OLLAMA_MAX_LOADED_MODELS':'3'}):
                with self.subTest(overrides=overrides),patch.dict(os.environ,overrides,clear=True), \
                     patch('grove_ollama.binary',return_value=exe), \
                     patch('grove_ollama.healthy',side_effect=[False,True]), \
                     patch('grove_ollama._proc',None),patch('grove_ollama.subprocess.Popen') as launch:
                    launch.return_value.poll.return_value=None
                    grove_ollama.ensure(folder)
                    env=launch.call_args.kwargs['env']
                    self.assertEqual(env['OLLAMA_NUM_PARALLEL'],overrides.get('OLLAMA_NUM_PARALLEL','1'))
                    self.assertEqual(env['OLLAMA_MAX_LOADED_MODELS'],overrides.get('OLLAMA_MAX_LOADED_MODELS','1'))

    def test_speech_cache_can_be_disabled_for_low_memory_devices(self):
        devices.release_speech_model();self.addCleanup(devices.release_speech_model)
        model=Mock(side_effect=lambda path:object())
        recognizer=lambda *args:SimpleNamespace(AcceptWaveform=lambda data:None,FinalResult=lambda:'{"text":"hello"}')
        with patch.dict('sys.modules',vosk=SimpleNamespace(Model=model,KaldiRecognizer=recognizer)), \
             patch.dict(os.environ,{'GROVE_SPEECH_CACHE':'0'}), \
             patch('devices.run',return_value=SimpleNamespace(stdout=bytes(640))):
            devices.listen('/models/voice',1);devices.listen('/models/voice',1)
            self.assertEqual(model.call_count,2)
            self.assertEqual(devices._speech_model.cache_info().currsize,0)
