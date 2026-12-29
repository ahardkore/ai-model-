"""Optional, opt-in container runner for tests and owner-chosen commands.

Docker isolates the process, not the host kernel. It requires a trusted,
locally installed image and a local Docker daemon. There is no shell: tests
run a fixed harness, and ``run_command`` executes one owner-supplied argv
(owner-invoked dashboard action only; models never choose host commands).
This is not a guarantee against malicious code.
"""
import os
from pathlib import Path
import re
import selectors
import shutil
import subprocess
import tempfile
import time
import secrets
import json
from code_workspace import MAX_FILE, _parts

MAX_OUTPUT = 64 * 1024
MAX_SNAPSHOT = 2 * 1024 * 1024
SOCKET = 'unix:///var/run/docker.sock'
# The in-container watchdog makes the container exit even if the dashboard or
# docker client dies. Docker then terminates remaining processes in the PID ns.
HARNESS = """import sys,unittest
suite = unittest.defaultTestLoader.discover('.', pattern='test*.py')
if suite.countTestCases() == 0:
    print('No Python unittest tests were discovered.', flush=True)
    sys.exit(2)
result = unittest.TextTestRunner(verbosity=2).run(suite)
sys.exit(0 if result.wasSuccessful() else 1)
"""
WRAPPER = """import subprocess,sys
try:
    p = subprocess.run([sys.executable, '-I', '-B', '-c', %r], timeout=25)
    sys.exit(p.returncode)
except subprocess.TimeoutExpired:
    print('Test time limit reached', flush=True)
    sys.exit(124)
""" % HARNESS
_ENTRYPOINT = re.compile(r'/[A-Za-z0-9._/+:-]{1,200}|[A-Za-z0-9][A-Za-z0-9._/+:-]{0,199}')


def available():
    image = os.environ.get('GROVE_CODE_TEST_IMAGE', '')
    if not image or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._/:@-]{0,255}', image):
        return False, 'An administrator must configure a trusted local GROVE_CODE_TEST_IMAGE.'
    if not shutil.which('docker') or not os.path.exists('/var/run/docker.sock'):
        return False, 'Local Docker is not available. No tests will be run.'
    return True, image


def pin_image():
    """Resolve the owner-configured local image without pulling or executing it."""
    ready,image=available()
    if not ready:raise ValueError(image)
    try:
        result=subprocess.run(['docker','--host',SOCKET,'image','inspect','--format={{.Id}}',image],
                              stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=5,check=False)
    except (OSError,subprocess.TimeoutExpired):
        raise ValueError('Could not inspect configured local test image') from None
    identifier=result.stdout.strip()
    if result.returncode or not re.fullmatch(r'sha256:[a-f0-9]{64}',identifier):
        raise ValueError('Configured test image is unavailable or has no immutable identity; no download attempted')
    return identifier


def _resolve_image(image_id=None):
    enabled, image = available()
    if not enabled:
        raise ValueError(image)
    if image_id is not None:
        if not re.fullmatch(r'sha256:[a-f0-9]{64}',image_id):raise ValueError('Invalid pinned test image identity')
        image=image_id
    return image


def validate_command(argv):
    """Bound an owner-supplied argv: no shell, no newlines, small fixed shape."""
    if not isinstance(argv,(list,tuple)) or not 1<=len(argv)<=16:
        raise ValueError('Choose a command of 1 to 16 arguments.')
    for item in argv:
        if (not isinstance(item,str) or not 1<=len(item)<=500
                or any(char in item for char in ('\n','\r','\0'))):
            raise ValueError('Command arguments must be short single-line text.')
    if not _ENTRYPOINT.fullmatch(argv[0]):
        raise ValueError('Command program must be a plain executable name or absolute path.')
    return list(argv)


def command(image, snapshot, name, argv=None):
    if argv is None:
        entrypoint, arguments = 'python3', ['-I', '-B', '-c', WRAPPER]
    else:
        entrypoint, arguments = argv[0], list(argv[1:])
    return ['docker', '--host', SOCKET, 'run', '--rm', '--name', name,
            '--pull=never', '--network=none', '--read-only', f'--user={os.getuid() or 65534}:{os.getgid() or 65534}',
            '--cap-drop=ALL', '--security-opt=no-new-privileges', '--pids-limit=64',
            '--memory=256m', '--cpus=1', '--ulimit=nofile=128:128',
            '--tmpfs=/tmp:rw,nosuid,nodev,noexec,size=64m',
            '--mount', f'type=bind,src={snapshot},dst=/project,readonly',
            '--workdir=/project', '--entrypoint='+entrypoint, image] + arguments


def _prepare(folder, workspace, drafts):
    """Validate the workspace/drafts and materialize the snapshot under folder."""
    folder.chmod(0o700)
    if os.getuid() == 0:
        os.chown(folder, 65534, 65534)
    listing = workspace.list_files(limit=201)
    if listing.get('errors'):
        raise ValueError('Project scan incomplete; could not read: ' + ', '.join(listing['errors'][:5]))
    if listing['limited'] or len(listing['files']) > 200:
        raise ValueError('Project exceeds the 200-file scan limit; use a smaller project folder.')
    if not isinstance(drafts, dict) or len(drafts) > 8:
        raise ValueError('Choose up to eight valid drafts.')
    excluded = {'node_modules', '__pycache__', 'venv', 'build', 'dist'}
    for path in drafts:
        _parts(path)
        change = drafts[path]
        if not isinstance(change, tuple) or len(change) != 2:
            raise ValueError('Invalid draft content.')
        before, after = change
        if (before is not None and not isinstance(before, str)) or not isinstance(after, str) or len(after.encode('utf-8')) > MAX_FILE:
            raise ValueError('Invalid draft content.')
        # Apply the same exclusions to drafts and saved files.
        if any(part in excluded for part in path.split('/')):
            raise ValueError(f'{path} is inside a folder excluded from test snapshots.')
    files = {}
    total = 0
    for name in listing['files']:
        try:
            content = workspace.read(name)
        except (OSError, ValueError) as exc:
            raise ValueError(f'Cannot include {name}: {exc}') from exc
        if content is None:
            raise ValueError('A project file disappeared while preparing the test. Try again.')
        files[name] = content
        total += len(content.encode('utf-8'))
        if total > MAX_SNAPSHOT:
            raise ValueError('Project exceeds the 2 MiB test snapshot limit.')
    for path, (before, after) in drafts.items():
        if files.get(path) != before or workspace.read(path) != before:
            raise ValueError(f'{path} changed or is excluded from the snapshot. Create a new draft.')
        total += len(after.encode('utf-8')) - len((before or '').encode('utf-8'))
        files[path] = after
    if len(files) > 200 or total > MAX_SNAPSHOT:
        raise ValueError('Draft snapshot exceeds the 200-file or 2 MiB limit.')
    names = set(files)
    for name in names:
        components = name.split('/')
        if any('/'.join(components[:i]) in names for i in range(1, len(components))):
            raise ValueError('A proposed file conflicts with a project directory.')
    root = folder
    for name, content in files.items():
        target = root.joinpath(*name.split('/'))
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
        # Account for a restrictive service umask so uid 65534 can traverse.
        parent = target.parent
        while parent != root:
            parent.chmod(0o700)
            if os.getuid() == 0:
                os.chown(parent, 65534, 65534)
            parent = parent.parent
        target.write_bytes(content.encode('utf-8'))
        target.chmod(0o600)
        if os.getuid() == 0:
            os.chown(target, 65534, 65534)
    # A draft's saved base must still match immediately before starting.
    # This is best-effort, not a cross-process lock on the project.
    for path, (before, _) in drafts.items():
        if workspace.read(path) != before:
            raise ValueError(f'{path} changed while preparing the test. Create a new draft.')
    return sorted(drafts)


def _execute(invocation, name):
    try:
        process = subprocess.Popen(invocation, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    except OSError as exc:
        raise ValueError('Could not start Docker: ' + str(exc)) from exc
    output = bytearray()
    reason = None
    selector = selectors.DefaultSelector()
    try:
        selector.register(process.stdout, selectors.EVENT_READ)
        deadline = time.monotonic() + 35
        while selector.get_map():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                reason = 'Host time limit reached.'
                break
            for key, _ in selector.select(min(remaining, 0.25)):
                data = os.read(key.fileobj.fileno(), 8192)
                if not data:
                    selector.unregister(key.fileobj)
                    break
                output.extend(data)
                if len(output) > MAX_OUTPUT:
                    del output[MAX_OUTPUT:]
                    reason = 'Output limit reached.'
                    break
            if reason:
                break
    except Exception as error:
        reason = 'Runner failed: ' + str(error)
    finally:
        selector.close()
        # The container may outlive its CLI, including after read errors or
        # early EOF. Always attempt removal and inspect Docker's exit code.
        try:
            cleanup = subprocess.run(['docker', '--host', SOCKET, 'rm', '-f', name],
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.PIPE, timeout=5, check=False)
            # --rm may already have removed a normally exited container.
            absent = b'No such container:' in (getattr(cleanup, 'stderr', b'') or b'')
            if cleanup.returncode and not absent:
                reason = (reason or '') + ' Container cleanup could not be confirmed; check Docker.'
        except (OSError, subprocess.TimeoutExpired):
            reason = (reason or '') + ' Container cleanup could not be confirmed; check Docker.'
        try:
            if reason and process.poll() is None:
                process.kill()
            status = process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            status = process.wait(timeout=5)
        finally:
            process.stdout.close()
    return status, output.decode('utf-8',errors='replace'), reason


def _result(invocation, image, drafts, status, output_text, reason, runner, success_message, failure_message):
    result={'command': invocation, 'status': status, 'output': output_text,
            'draft_files': drafts,
            'environment': {'image_id':image if image.startswith('sha256:') else None,
                            'image':image,'network':'none','runner':runner},
            'message': reason or (success_message if status == 0 else failure_message)}
    if status==125 and 'cannot connect to the docker daemon' in output_text.casefold() and not reason:
        result['retryable']=True
    return result


def run_tests(workspace, drafts=None, *, image_id=None):
    image=_resolve_image(image_id)
    if drafts is None:
        drafts = {}
    with tempfile.TemporaryDirectory(prefix='grove-test-') as folder:
        root = Path(folder)
        draft_files=_prepare(root, workspace, drafts)
        name = 'grove-test-' + secrets.token_hex(12)
        invocation = command(image, folder, name)
        status, output_text, reason = _execute(invocation, name)
    return _result(invocation, image, draft_files, status, output_text, reason,
                   'grove-isolated-unittest-v1',
                   'Tests finished successfully.', 'Tests failed or the container could not start.')


COVERAGE_MARKER = 'GROVE_COVERAGE_JSON '  # must match coverage_driver.MARKER
PROFILE_MARKER = 'GROVE_PROFILE_JSON '  # must match profile_driver.MARKER


def _parse_coverage(output_text):
    """Extract the driver's coverage JSON line; anything malformed -> None."""
    payload = None
    for line in str(output_text).splitlines():
        if line.startswith(COVERAGE_MARKER):
            try:
                payload = json.loads(line[len(COVERAGE_MARKER):])
            except ValueError:
                payload = None
    if not isinstance(payload, dict):
        return None
    files = payload.get('files')
    if not isinstance(files, dict) or len(files) > 512:
        return None
    cleaned = {}
    for name, row in files.items():
        if not isinstance(name, str) or len(name) > 300 or not isinstance(row, dict):
            continue
        executable, covered = row.get('executable'), row.get('covered')
        if type(executable) is int and type(covered) is int and 0 <= covered <= executable <= 100000:
            cleaned[name] = dict(executable=executable, covered=covered,
                                 percent=round(100.0 * covered / executable, 1) if executable else 100.0)
    tests = payload.get('tests')
    return dict(tests=tests if type(tests) is int and 0 <= tests <= 100000 else 0, files=cleaned)


def run_coverage(workspace, drafts=None, *, image_id=None):
    """Run the isolated unittest harness under stdlib trace (coverage_driver).

    The trusted coverage driver is injected as a snapshot draft, so a
    workspace file of the same name can never substitute it. Owner-invoked
    only (dashboard action); same isolation as run_tests. The returned
    record gains a coverage key: per-file executable/covered line counts
    for project Python files, or None when no valid coverage line arrived.
    """
    image = _resolve_image(image_id)
    drafts = dict(drafts or {})
    driver_path = Path(__file__).resolve().parent / 'coverage_driver.py'
    try:
        driver_source = driver_path.read_text(encoding='utf-8')
    except OSError as exc:
        raise ValueError('Coverage driver is unavailable in this Grove installation.') from exc
    if len(driver_source.encode('utf-8')) > MAX_FILE:
        raise ValueError('Coverage driver exceeds the snapshot file limit.')
    existing = workspace.read('grove_coverage_driver.py')
    drafts['grove_coverage_driver.py'] = (existing if isinstance(existing, str) else None, driver_source)
    with tempfile.TemporaryDirectory(prefix='grove-test-') as folder:
        root = Path(folder)
        draft_files = _prepare(root, workspace, drafts)
        name = 'grove-coverage-' + secrets.token_hex(12)
        invocation = command(image, folder, name, argv=['python3', '-I', '-B', 'grove_coverage_driver.py'])
        status, output_text, reason = _execute(invocation, name)
    result = _result(invocation, image, draft_files, status, output_text, reason,
                     'grove-isolated-coverage-v1',
                     'Tests finished successfully.', 'Tests failed or the container could not start.')
    result['coverage'] = _parse_coverage(output_text)
    return result


def _parse_profile(output_text):
    """Extract the profile driver's JSON line; anything malformed -> None."""
    payload = None
    for line in str(output_text).splitlines():
        if line.startswith(PROFILE_MARKER):
            try:
                payload = json.loads(line[len(PROFILE_MARKER):])
            except ValueError:
                payload = None
    if not isinstance(payload, dict):
        return None
    functions = payload.get('functions')
    if not isinstance(functions, list) or len(functions) > 25:
        return None
    cleaned = []
    for row in functions:
        if not isinstance(row, dict):
            continue
        func, calls = row.get('func'), row.get('calls')
        tottime, cumtime = row.get('tottime'), row.get('cumtime')
        if (isinstance(func, str) and 1 <= len(func) <= 300 and type(calls) is int
                and 0 <= calls <= 10 ** 9
                and isinstance(tottime, (int, float)) and not isinstance(tottime, bool)
                and isinstance(cumtime, (int, float)) and not isinstance(cumtime, bool)
                and 0 <= tottime and 0 <= cumtime):
            cleaned.append(dict(func=func, calls=calls,
                                tottime=round(float(tottime), 4), cumtime=round(float(cumtime), 4)))
    tests = payload.get('tests')
    return dict(tests=tests if type(tests) is int and 0 <= tests <= 100000 else 0,
                functions=cleaned)


def run_profile(workspace, drafts=None, *, image_id=None):
    """Run the isolated unittest harness under cProfile (profile_driver).

    The trusted profile driver is injected as a snapshot draft, so a
    workspace file of the same name can never substitute it. Owner-invoked
    only (dashboard action); same isolation as run_tests. The returned
    record gains a profile key: the top project functions by cumulative
    time, or None when no valid profile line arrived.
    """
    image = _resolve_image(image_id)
    drafts = dict(drafts or {})
    driver_path = Path(__file__).resolve().parent / 'profile_driver.py'
    try:
        driver_source = driver_path.read_text(encoding='utf-8')
    except OSError as exc:
        raise ValueError('Profile driver is unavailable in this Grove installation.') from exc
    if len(driver_source.encode('utf-8')) > MAX_FILE:
        raise ValueError('Profile driver exceeds the snapshot file limit.')
    existing = workspace.read('grove_profile_driver.py')
    drafts['grove_profile_driver.py'] = (existing if isinstance(existing, str) else None, driver_source)
    with tempfile.TemporaryDirectory(prefix='grove-test-') as folder:
        root = Path(folder)
        draft_files = _prepare(root, workspace, drafts)
        name = 'grove-profile-' + secrets.token_hex(12)
        invocation = command(image, folder, name, argv=['python3', '-I', '-B', 'grove_profile_driver.py'])
        status, output_text, reason = _execute(invocation, name)
    result = _result(invocation, image, draft_files, status, output_text, reason,
                     'grove-isolated-profile-v1',
                     'Tests finished successfully.', 'Tests failed or the container could not start.')
    result['profile'] = _parse_profile(output_text)
    return result


def run_command(workspace, argv, drafts=None, *, image_id=None):
    """Run one owner-supplied argv in the same isolated container as tests.

    Owner-invoked only (dashboard action). The workspace snapshot is mounted
    read-only with no network, so a command can inspect and execute against
    the project copy but cannot write back or reach the host network.
    """
    image=_resolve_image(image_id)
    argv=validate_command(argv)
    if drafts is None:
        drafts = {}
    with tempfile.TemporaryDirectory(prefix='grove-test-') as folder:
        root = Path(folder)
        draft_files=_prepare(root, workspace, drafts)
        name = 'grove-command-' + secrets.token_hex(12)
        invocation = command(image, folder, name, argv)
        status, output_text, reason = _execute(invocation, name)
    return _result(invocation, image, draft_files, status, output_text, reason,
                   'grove-isolated-command-v1',
                   'Command finished successfully.', 'Command failed or the container could not start.')
