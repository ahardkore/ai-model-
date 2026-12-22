"""Run tiny's CLI and mark a finished Studio job for restart recovery."""
import runpy
import sys
from pathlib import Path
from cpu_policy import configure_cpu_threads, lower_background_priority

configure_cpu_threads()
lower_background_priority()

marker = Path(sys.argv[1])
tiny = Path(__file__).with_name('tiny.py')
sys.argv = [str(tiny), *sys.argv[2:]]
from training_progress import ProgressOutput
original_output = sys.stdout
sys.stdout = ProgressOutput(original_output, marker.parent / 'training-progress.json')
try:
    runpy.run_path(str(tiny), run_name='__main__')
finally:
    sys.stdout = original_output
# Created only after the complete output archive has been written successfully.
tmp = marker.with_suffix('.done.tmp')
tmp.write_text('complete\n')
tmp.replace(marker)
