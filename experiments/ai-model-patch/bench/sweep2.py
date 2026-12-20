"""Run a config list (JSON) against one source tree."""
import json, subprocess, sys
from pathlib import Path

root, out_path, crops, steps, config_path = sys.argv[1], Path(sys.argv[2]), [int(c) for c in sys.argv[3].split(',')], int(sys.argv[4]), sys.argv[5]
CONFIGS = json.loads(Path(config_path).read_text())
records = []
for entry in CONFIGS:
    name, lr, kwargs = entry['name'], entry['lr'], entry.get('kw', {})
    run_steps = entry.get('steps', steps)
    for crop in crops:
        cmd = [sys.executable, '/tmp/bench/run.py', '--root', root, '--steps', str(run_steps), '--lr', str(lr),
               '--crop', str(crop), '--kw', json.dumps(kwargs),
               '--width', str(entry.get('width', 64)), '--layers', str(entry.get('layers', 2)),
               '--heads', str(entry.get('heads', 4)), '--context', str(entry.get('context', 64))]
        proc = subprocess.run(cmd, capture_output=True, text=True, cwd=root)
        if proc.returncode:
            print(name, 'FAILED', proc.stderr[-500:]); continue
        rec = json.loads([l for l in proc.stdout.splitlines() if l.startswith('{')][-1])
        rec['name'] = name
        records.append(rec)
        print(f"{name:26s} crop{crop} lr{lr:<7} steps{run_steps} loss {rec['val_loss']:.4f} {rec['train_seconds']:.1f}s", flush=True)
out_path.write_text(json.dumps(records, indent=1))
