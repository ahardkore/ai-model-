"""Grove-managed Ollama runtime for Linux x86-64 and ARM64.

Runtime is installed in the private Grove data directory, never system-wide.
"""
import atexit
import file_locks as fcntl
import hashlib
from http.client import HTTPConnection, HTTPException
import os
from pathlib import Path, PurePosixPath
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request

VERSION = '0.13.5'
ASSETS = {
    'x86_64': ('amd64', 2040202429, '41fb93ff8be35e4d2d22bafd1c42b487efb15b766076d976766bd1ee4db3f8e2'),
    'aarch64': ('arm64', 2136512171, '35898a3e6e6b3aa373e6ba381336bcfd5305f115a4c45dc8738cf96e25e0a557'),
}
MAX_UNPACKED = 9 * 1024**3
MAX_ENTRIES = 30000
_proc = None


def storage_root(root):
    """Managed runtime and model files only; an explicit external path must already exist."""
    value = os.environ.get('GROVE_OLLAMA_ROOT')
    if value is None:
        return Path(root).resolve()
    if not value.strip() or '\x00' in value:
        raise ValueError('GROVE_OLLAMA_ROOT must be an absolute path to an existing writable directory.')
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise ValueError('GROVE_OLLAMA_ROOT must be an absolute path to an existing writable directory.')
    try:
        path = path.resolve()
        if path == Path(path.anchor) or not path.is_dir():
            raise ValueError('GROVE_OLLAMA_ROOT must point to an existing writable directory, not a filesystem root; mount it before setup.')
        if not os.access(path, os.W_OK | os.X_OK):
            raise ValueError('GROVE_OLLAMA_ROOT is not writable by Grove; check the mount permissions.')
    except OSError as error:
        raise ValueError('Cannot access GROVE_OLLAMA_ROOT; check that the external storage is mounted.') from error
    return path


def binary(root):
    return storage_root(root) / 'ollama-runtime' / VERSION / 'bin' / 'ollama'


def model_directory(root):
    return storage_root(root) / 'ollama-models'


def _free_space(path, minimum, purpose):
    available = shutil.disk_usage(path).free
    if available < minimum * 1024**3:
        raise ValueError(f'{purpose} needs at least {minimum} GiB free disk space in the managed Ollama storage.')


def install(root, progress=None, model_gib=0):
    progress = progress or (lambda *args: None)
    if type(model_gib) is not int or not 0 <= model_gib <= 50:
        raise ValueError('Invalid managed model disk allowance.')
    if platform.system() == 'Windows':
        # Grove does not download a Windows runtime: Ollama ships its own
        # installer, and a running Ollama on 127.0.0.1:11434 is all Grove needs.
        raise ValueError('Grove cannot download Ollama for Windows. Install Ollama for Windows from '
                         'https://ollama.com/download, start it, then run this setup again: Grove '
                         'uses an Ollama that is already listening on 127.0.0.1:11434 and only '
                         'downloads the model.')
    if platform.system() != 'Linux' or platform.machine() not in ASSETS:
        raise ValueError('Automatic Ollama installation supports Linux x86-64 and ARM64 only.')
    root = storage_root(root)
    target = binary(root)
    if target.is_file() and os.access(target, os.X_OK):
        if model_gib:
            _free_space(root, model_gib, 'The selected model')
        progress('runtime_ready')
        return target
    arch, expected_size, checksum = ASSETS[platform.machine()]
    base = target.parent.parent.parent
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Only this setup worker can install; clean leftovers from interrupted attempts.
    for old in base.glob('.install-*'):
        if old.is_dir() and not old.is_symlink():
            shutil.rmtree(old)
    _free_space(base, 13 + model_gib, 'Automatic runtime and model installation')
    with tempfile.TemporaryDirectory(prefix='.install-', dir=base) as tmp:
        work = Path(tmp)
        archive = work / 'runtime.tgz'
        url = f'https://github.com/ollama/ollama/releases/download/v{VERSION}/ollama-linux-{arch}.tgz'
        digest = hashlib.sha256()
        count = 0
        progress('downloading_runtime', 0, expected_size)
        with urllib.request.urlopen(url, timeout=60) as response, archive.open('wb') as out:
            while True:
                chunk = response.read(1024*1024)
                if not chunk:
                    break
                count += len(chunk)
                if count > expected_size:
                    raise ValueError('Runtime download exceeded the expected size.')
                digest.update(chunk)
                out.write(chunk)
                progress('downloading_runtime', count, expected_size)
        progress('verifying_runtime')
        if count != expected_size or digest.hexdigest() != checksum:
            raise ValueError('Runtime download failed its pinned size or checksum verification.')
        stage = work / 'unpacked'
        stage.mkdir(mode=0o700)
        progress('extracting_runtime')
        extract_archive(archive, stage)
        exe = stage / 'bin' / 'ollama'
        if not exe.is_file() or exe.is_symlink() or not os.access(exe, os.X_OK):
            raise ValueError('Runtime archive did not contain the expected executable.')
        if target.parent.parent.exists():
            raise ValueError('Existing runtime installation is incomplete; inspect it before retrying.')
        os.rename(stage, target.parent.parent)
    return target


def extract_archive(archive, dest):
    """Extract bounded regular files, dirs, and safe internal symlinks only."""
    dest = Path(dest).resolve()
    total = entries = 0
    with tarfile.open(archive, mode='r|gz') as tar:
        for member in tar:
            entries += 1
            name = PurePosixPath(member.name)
            if entries > MAX_ENTRIES or name.is_absolute() or '..' in name.parts:
                raise ValueError('Unsafe runtime archive path or entry count.')
            path = dest.joinpath(*name.parts)
            if not path.resolve().is_relative_to(dest):
                raise ValueError('Unsafe runtime archive path.')
            if member.isdir():
                path.mkdir(parents=True, exist_ok=True)
            elif member.isfile():
                total += member.size
                if total > MAX_UNPACKED or member.size < 0:
                    raise ValueError('Runtime archive exceeds extraction limit.')
                path.parent.mkdir(parents=True, exist_ok=True)
                if path.exists() or path.is_symlink():
                    raise ValueError('Duplicate runtime archive entry.')
                source = tar.extractfile(member)
                if source is None:
                    raise ValueError('Invalid runtime archive entry.')
                with source, path.open('xb') as output:
                    shutil.copyfileobj(source, output, 1024*1024)
                path.chmod(member.mode & 0o755)
            elif member.issym():
                link = PurePosixPath(member.linkname)
                if link.is_absolute() or not (path.parent / member.linkname).resolve().is_relative_to(dest):
                    raise ValueError('Unsafe runtime archive link.')
                path.parent.mkdir(parents=True, exist_ok=True)
                if path.exists() or path.is_symlink():
                    raise ValueError('Duplicate runtime archive entry.')
                path.symlink_to(member.linkname)
            else:
                raise ValueError('Unsupported runtime archive entry.')


def healthy():
    conn = HTTPConnection('127.0.0.1', 11434, timeout=2)
    try:
        conn.request('GET', '/api/version')
        res = conn.getresponse()
        data = res.read(4097)
        return res.status == 200 and len(data) <= 4096 and b'version' in data
    except (OSError, HTTPException):
        return False
    finally:
        conn.close()


def _apply_tight_env(env):
    """Tight-profile (pi5-4gb) tweaks for the managed Ollama subprocess.

    Only OLLAMA_KV_CACHE_TYPE=q8_0, and only under the tight tier: the
    managed server then halves its KV RAM, freeing the difference for
    weights on a host with ~2 GiB free. Operator values already in the
    environment win (setdefault); older runtimes ignore the variable.
    """
    try:
        import low_power
    except Exception:
        return env
    if low_power.tight():
        env.setdefault('OLLAMA_KV_CACHE_TYPE', 'q8_0')
    return env


def _launcher_output(log):
    """Last lines of the unnamed startup log, for an actionable startup error."""
    try:
        log.flush()
        log.seek(0, os.SEEK_END)
        size = log.tell()
        log.seek(max(0, size - 2000))
        text = log.read(2000).decode('utf8', 'replace').strip()
    except (OSError, ValueError):
        return ''
    return (' Launcher output: ' + text) if text else ''


def ensure(root):
    """Use a running local Ollama or start Grove's own; never install here."""
    global _proc
    root = Path(root).resolve()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (root / '.ollama-start.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if healthy():
            return
        exe = binary(root)
        if not exe.is_file() or not os.access(exe, os.X_OK):
            raise ValueError('Grove Ollama runtime is missing; run chat model setup again.')
        models = model_directory(root)
        models.mkdir(mode=0o700, parents=True, exist_ok=True)
        env = _apply_tight_env(os.environ.copy())
        env.setdefault('OLLAMA_NUM_PARALLEL', '1')
        env.setdefault('OLLAMA_MAX_LOADED_MODELS', '1')
        env.update(OLLAMA_HOST='127.0.0.1:11434', OLLAMA_MODELS=str(models))
        # The dashboard owns and stops its process on exit. A setup worker will
        # also stop its own process after the pull completes.
        launcher = Path(__file__).with_name('ollama_launcher.py')
        # Unnamed temporary log: keeps the launcher's real error available when it
        # exits early, without growing a file while the server runs.
        log = tempfile.TemporaryFile()
        try:
            _proc = subprocess.Popen([sys.executable, str(launcher), str(os.getpid()), str(exe), 'serve'],
                                     env=env, stdin=subprocess.DEVNULL,
                                     stdout=log, stderr=subprocess.STDOUT)
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                code = _proc.poll()
                if code is not None:
                    raise ValueError('Grove could not start Ollama; port 11434 may be in use'
                                     f' (launcher exit code {code}).' + _launcher_output(log))
                if healthy():
                    return
                time.sleep(.25)
            stop()
            raise ValueError('Grove Ollama did not become ready.' + _launcher_output(log))
        finally:
            log.close()


def stop():
    global _proc
    if _proc is not None:
        proc, _proc = _proc, None
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)


atexit.register(stop)
