"""Temporary CI diagnostic: replay Playwright JSON failures as annotations."""
import json
import sys

path = sys.argv[1] if len(sys.argv) > 1 else 'pw-results.json'
try:
    raw = open(path).read()
    data = json.loads(raw[raw.find('{'):])
except Exception as error:  # noqa: BLE001 - diagnostic script
    print(f"::error::pw summary: cannot read {path}: {error}")
    raise SystemExit(1)

fails = []


def walk(suite):
    for spec in suite.get('specs', []):
        for test in spec.get('tests', []):
            for result in test.get('results', []):
                if result.get('status') in ('failed', 'timedOut', 'interrupted'):
                    message = ((result.get('error') or {}).get('message') or '')
                    message = message.replace('%', '%25').replace('\r', '').replace('\n', ' | ')[:400]
                    fails.append(f"{spec.get('title')}: {message}")
    for child in suite.get('suites', []):
        walk(child)


for suite in data.get('suites', []):
    walk(suite)
for failure in fails[:40]:
    print(f"::error::{failure}")
print(f"::error::PW FAILURES: {len(fails)}")
raise SystemExit(1 if fails else 0)
