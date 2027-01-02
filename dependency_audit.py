"""Audit the runtime requirement files with pip-audit.

Each exception below names one advisory that has no fixed release yet. Every
exception has an expiry date, and the check fails after it, so an accepted
risk has to be decided again rather than becoming permanent. Run in CI as the
dependency-audit job; needs pip-audit on PATH.
"""
import datetime
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
AUDIT_TIMEOUT_SECONDS = 600
REQUIREMENT_FILES = ('requirements.txt', 'requirements-zero.txt',
                     'requirements-zero-extras.txt', 'requirements-wakeword.txt')

# Grove does not call ImageMath, the only code path in the advisory.
EXCEPTIONS = (
    {'id': 'CVE-2026-137940', 'package': 'pillow', 'expires': '2027-06-30',
     'reason': 'ImageMath INT32_MIN / -1; no fixed release. Grove does not call ImageMath.'},
)


def expired(today, exceptions=EXCEPTIONS):
    return [item for item in exceptions if datetime.date.fromisoformat(item['expires']) < today]


def audit_command(path, exceptions=EXCEPTIONS):
    command = ['pip-audit', '-r', str(path), '--progress-spinner', 'off']
    for item in exceptions:
        command += ['--ignore-vuln', item['id']]
    return command


def main(today=None):
    today = today or datetime.datetime.now(datetime.timezone.utc).date()
    late = expired(today)
    if late:
        for item in late:
            print(f"Accepted risk {item['id']} ({item['package']}) expired {item['expires']}; decide it again.")
        return 1
    status = 0
    for name in REQUIREMENT_FILES:
        path = ROOT / name
        if not path.is_file():
            print(f'Missing requirements file: {name}')
            return 1
        try:
            result = subprocess.run(audit_command(path), cwd=ROOT, timeout=AUDIT_TIMEOUT_SECONDS)
            failed = result.returncode != 0
        except subprocess.TimeoutExpired:
            failed = True
        if failed:
            print(f'pip-audit failed for {name}')
            status = 1
    return status


if __name__ == '__main__':
    sys.exit(main())
