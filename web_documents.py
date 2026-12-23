"""Document extraction in a killable child; local bounded OCR, no macros or external links."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def extract(raw,kind):
    if kind not in ('pdf','docx') or not isinstance(raw,bytes) or len(raw)>4*1024*1024:raise ValueError('Unsupported or oversized document')
    with tempfile.TemporaryDirectory(prefix='grove-document-') as folder:
        path=Path(folder)/('input.'+kind);path.write_bytes(raw)
        try:result=subprocess.run([sys.executable,'-I',str(Path(__file__).with_name('web_document_worker.py')),str(path),kind],
                                  stdin=subprocess.DEVNULL,capture_output=True,timeout=60,check=False)
        except (OSError,subprocess.TimeoutExpired):raise ValueError('Document parser timed out or could not start') from None
        if result.returncode or len(result.stdout)>256*1024:raise ValueError('Document extraction failed or exceeded parser limits; encrypted/malformed files may not be supported')
        try:data=json.loads(result.stdout)
        except ValueError:raise ValueError('Document parser returned invalid data') from None
        if not isinstance(data,dict) or not isinstance(data.get('text'),str):raise ValueError('Invalid document extraction')
        return data
