"""Run the supported offline suite: python run_tests.py [unittest options]."""
import os
import subprocess
import sys
from pathlib import Path

if __name__ == '__main__':
    env = dict(os.environ, OPENBLAS_NUM_THREADS=os.environ.get('OPENBLAS_NUM_THREADS', '1'))
    raise SystemExit(subprocess.call([sys.executable, '-B', '-m', 'unittest', 'discover',
                                     '-s', 'tests', *sys.argv[1:]],
                                    cwd=Path(__file__).resolve().parent, env=env))
