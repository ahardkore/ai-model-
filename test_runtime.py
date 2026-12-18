import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


class Runtime(unittest.TestCase):
    @unittest.skipUnless(shutil.which('g++'), 'requires g++')
    def test_standalone(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest('requires numpy')
        from convert import export
        from tiny import train, quantize
        with tempfile.TemporaryDirectory() as folder:
            exe = Path(folder)/'grove'
            binary = exe.with_suffix('.grove')
            archive = exe.with_suffix('.npz')
            subprocess.run(['g++','-std=c++17','grove.cpp','native.cpp','-o',exe],check=True)
            for modern in (True,False):
                model = train('café café café abc', 5, width=8, heads=2, layers=2, context=5,
                              rope=modern, modern=modern, kv_heads=1, merges=2)
                np.savez(archive, **quantize(model))
                with binary.open('wb') as f:
                    export(archive,f)
                out = subprocess.check_output([exe,binary,'café','20'],text=True)
                self.assertTrue(out.startswith('café'))
                from worker import Worker
                worker = Worker(binary,20,exe)
                try:
                    for _ in range(2):
                        self.assertEqual(worker.generate("café",20)+"\n",out)
                        with self.assertRaises(ValueError):
                            worker.generate("?",20)
                finally:
                    worker.close()
                if Path('grove.so').exists():
                    from tiny import Engine
                    self.assertEqual(out, Engine(archive,native=True).generate('café',20,0)+'\n')
            for chat in (False,True):
                source = '{"user":"hello","assistant":"hi"}' if chat else 'abc cab abc'
                model = train(source,3,byte=True,chat=chat,width=8,merges=2)
                np.savez(archive, **quantize(model))
                with binary.open('wb') as stream:
                    export(archive,stream)
                worker = Worker(binary,12,exe)
                try:
                    self.assertEqual(worker.chat,chat)
                    self.assertTrue(worker.byte)
                    output = worker.generate('東京🌱',12)
                    if Path('grove.so').exists():
                        self.assertEqual(output,Engine(archive,native=True).generate('東京🌱',12,0))
                finally:
                    worker.close()
            binary.write_bytes(binary.read_bytes()[:-1])
            self.assertNotEqual(subprocess.run([exe,binary,'a'],capture_output=True).returncode,0)
