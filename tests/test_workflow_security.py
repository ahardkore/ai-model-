"""GitHub Actions workflow security rules, checked as text (stdlib only).

The rules follow the common GitHub Actions hardening checks: every third-party
action pinned to a full commit SHA, no write-all token, no pull_request_target,
no untrusted event text inside the workflow, a timeout on every job, and
concurrency only where cancelling is safe. The checks also run on synthetic
bad workflows, so a passing suite means the checker can fail.

Run with: python -m unittest tests.test_workflow_security -v
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / '.github' / 'workflows'
RELEASE_WORKFLOWS = ('build-installers.yml', 'publish-installers.yml')

USES_PINNED = re.compile(r'^\s*(?:-\s*)?uses:\s*([A-Za-z0-9._-]+/[A-Za-z0-9._/-]+)@([0-9a-f]{40})\s+#\s*(\S+)\s*$')
USES_ANY = re.compile(r'^\s*(?:-\s*)?uses:\s*(\S+)')
# Event fields an outside contributor can write. Interpolating them into a
# workflow lets their text become shell or expression input.
UNTRUSTED_EVENT = re.compile(
    r'\$\{\{\s*github\.event\.(?:'
    r'issue\.(?:title|body)|pull_request\.(?:title|body|head\.ref|head\.label)|'
    r'comment\.body|review\.body|review_comment\.body|discussion\.(?:title|body)|'
    r'head_commit\.message|commits\[[^\]]*\]\.message|workflow_run\.head_branch)\s*\}\}')


def problems_in(text):
    """Every rule violation in one workflow's text, as short strings."""
    found = []
    for number, line in enumerate(text.split('\n'), start=1):
        if line.lstrip().startswith('#'):
            continue
        if USES_ANY.match(line) and not USES_PINNED.match(line):
            found.append('line %d: action is not pinned to a 40-character SHA with a tag comment' % number)
        if re.search(r'permissions:\s*write-all', line):
            found.append('line %d: permissions: write-all' % number)
        if re.match(r'^\s*pull_request_target\s*:', line) or re.match(r'^on:\s*.*pull_request_target', line):
            found.append('line %d: pull_request_target trigger' % number)
        if UNTRUSTED_EVENT.search(line):
            found.append('line %d: untrusted event text interpolated into the workflow' % number)
    found.extend(job_timeout_problems(text))
    return found


def job_timeout_problems(text):
    """Each job under jobs: must set timeout-minutes."""
    found = []
    if '\njobs:\n' not in '\n' + text:
        return found
    body = text.split('\njobs:\n', 1)[1].split('\n')
    current = None
    seen = {}
    for line in body:
        job = re.match(r'^  ([A-Za-z0-9_-]+):\s*$', line)
        if job:
            current = job.group(1)
            seen[current] = False
        elif current and re.match(r'^    timeout-minutes:\s*\d+\s*$', line):
            seen[current] = True
    for name, has_timeout in seen.items():
        if not has_timeout:
            found.append('job %s has no timeout-minutes' % name)
    return found


def cancels_in_progress(text):
    return bool(re.search(r'cancel-in-progress:\s*true', text))


class WorkflowsInRepository(unittest.TestCase):

    def workflow_texts(self):
        paths = sorted(WORKFLOWS.glob('*.yml'))
        self.assertTrue(paths, 'expected workflow files')
        return {path.name: path.read_text(encoding='utf-8') for path in paths}

    def test_no_workflow_breaks_a_rule(self):
        for name, text in self.workflow_texts().items():
            with self.subTest(workflow=name):
                self.assertEqual(problems_in(text), [])

    def test_every_action_reference_is_a_pinned_sha_with_its_tag(self):
        for name, text in self.workflow_texts().items():
            for line in text.split('\n'):
                if USES_ANY.match(line):
                    with self.subTest(workflow=name, line=line.strip()):
                        self.assertIsNotNone(USES_PINNED.match(line))

    def test_the_release_workflows_never_cancel_a_run_in_progress(self):
        texts = self.workflow_texts()
        for name in RELEASE_WORKFLOWS:
            with self.subTest(workflow=name):
                self.assertFalse(cancels_in_progress(texts[name]))

    def test_the_test_workflow_cancels_superseded_runs(self):
        text = self.workflow_texts()['tests.yml']
        self.assertIn('concurrency:\n  group: ${{ github.workflow }}-${{ github.ref }}\n  cancel-in-progress: true\n', text)

    def test_dependabot_keeps_pinned_actions_and_python_pins_current(self):
        text = (ROOT / '.github' / 'dependabot.yml').read_text(encoding='utf-8')
        self.assertIn('package-ecosystem: "github-actions"', text)
        self.assertIn('package-ecosystem: "pip"', text)
        self.assertIn('interval: "weekly"', text)


class CheckerCatchesBadWorkflows(unittest.TestCase):
    """The same checks must fail on the mistakes they exist to catch."""

    GOOD = (
        'name: Build\n'
        'on: push\n'
        'permissions:\n  contents: read\n'
        'jobs:\n'
        '  build:\n'
        '    runs-on: ubuntu-24.04\n'
        '    timeout-minutes: 20\n'
        '    steps:\n'
        '      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7\n'
    )

    def test_the_known_good_sample_passes(self):
        self.assertEqual(problems_in(self.GOOD), [])

    def test_a_tag_pin_is_rejected(self):
        bad = self.GOOD.replace('3d3c42e5aac5ba805825da76410c181273ba90b1 # v7', 'v7')
        self.assertTrue(any('not pinned' in p for p in problems_in(bad)))

    def test_a_short_sha_is_rejected(self):
        bad = self.GOOD.replace('3d3c42e5aac5ba805825da76410c181273ba90b1 # v7', 'abc1234 # v7')
        self.assertTrue(any('not pinned' in p for p in problems_in(bad)))

    def test_write_all_is_rejected(self):
        bad = self.GOOD.replace('permissions:\n  contents: read', 'permissions: write-all')
        self.assertTrue(any('write-all' in p for p in problems_in(bad)))

    def test_pull_request_target_is_rejected(self):
        bad = self.GOOD.replace('on: push', 'on:\n  pull_request_target:')
        self.assertTrue(any('pull_request_target' in p for p in problems_in(bad)))

    def test_untrusted_event_text_is_rejected(self):
        bad = self.GOOD + '      - run: echo "${{ github.event.issue.title }}"\n'
        self.assertTrue(any('untrusted' in p for p in problems_in(bad)))

    def test_trusted_event_fields_are_allowed(self):
        ok = self.GOOD + '      - run: echo "${{ github.sha }} ${{ github.event.pull_request.number }}"\n'
        self.assertEqual(problems_in(ok), [])

    def test_a_job_without_a_timeout_is_rejected(self):
        bad = self.GOOD.replace('    timeout-minutes: 20\n', '')
        self.assertTrue(any('no timeout-minutes' in p for p in problems_in(bad)))

    def test_cancelling_a_release_is_detected(self):
        self.assertTrue(cancels_in_progress('concurrency:\n  cancel-in-progress: true\n'))
        self.assertFalse(cancels_in_progress('concurrency:\n  cancel-in-progress: false\n'))


if __name__ == '__main__':
    unittest.main()
