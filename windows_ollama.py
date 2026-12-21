"""Windows Ollama runtime archive preparation (not yet wired to the dashboard).

The downloaded upstream archive is pinned by size and SHA-256 and is never
executed here. A future Windows supervisor must own the runtime and setup job
before the dashboard may expose this installer.
"""
import hashlib
import os
from pathlib import Path, PureWindowsPath
import platform
import re
import shutil
import stat
import tempfile
import urllib.request
import zipfile

VERSION = '0.13.5'
ASSETS = {
    'AMD64': ('amd64', 2046225891, '086ca4e303ab44b232246f5d268e3b4f05e5d91856e4ac645c3e2f8268ea20a8'),
}
MAX_ENTRIES = 30000
MAX_UNPACKED = 9 * 1024**3
MIN_FREE = 13 * 1024**3
RESERVED = re.compile(r'^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?$', re.I)


def binary(root):
    return Path(root) / 'ollama-runtime' / (VERSION + '-windows-amd64') / 'ollama.exe'


def _parts(name):
    # Treat both separators as separators even on POSIX test hosts. Refuse the
    # Win32 namespace, ADS, device names and names Win32 silently normalizes.
    name = name.replace('\\', '/')
    windows = PureWindowsPath(name)
    if not name or name.startswith('/') or windows.drive or windows.root:
        raise ValueError('Unsafe runtime archive path.')
    parts = name.rstrip('/').split('/')
    if not parts or len(parts) > 64 or any(
        not part or part in ('.', '..') or part.endswith((' ', '.')) or
        any(ord(c) < 32 or c in '<>:"|?*' for c in part) or RESERVED.fullmatch(part)
        for part in parts
    ):
        raise ValueError('Unsafe runtime archive path.')
    if len('/'.join(parts)) > 220:
        raise ValueError('Runtime archive path is too long.')
    return parts


def extract_archive(archive, destination):
    """Extract bounded regular files and directories, rejecting ZIP links."""
    destination = Path(destination)
    seen = set()
    total = 0
    with zipfile.ZipFile(archive) as zf:
        entries = zf.infolist()
        if len(entries) > MAX_ENTRIES:
            raise ValueError('Runtime archive contains too many entries.')
        for entry in entries:
            parts = _parts(entry.filename)
            normalized = '/'.join(parts).casefold()
            if normalized in seen:
                raise ValueError('Duplicate runtime archive entry.')
            seen.add(normalized)
            mode = entry.external_attr >> 16
            kind = stat.S_IFMT(mode)
            if kind not in (0, stat.S_IFREG, stat.S_IFDIR) or entry.flag_bits & 1:
                raise ValueError('Unsupported runtime archive entry.')
            if entry.is_dir() != (kind == stat.S_IFDIR) and kind != 0:
                raise ValueError('Invalid runtime archive entry type.')
            total += entry.file_size
            if entry.file_size < 0 or total > MAX_UNPACKED:
                raise ValueError('Runtime archive exceeds extraction limit.')
            path = destination.joinpath(*parts)
            if entry.is_dir():
                path.mkdir(parents=True, exist_ok=True)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                # Exclusive creation also catches file/directory collisions.
                with zf.open(entry) as source, path.open('xb') as target:
                    shutil.copyfileobj(source, target, 1024 * 1024)


def install(root, progress=None):
    """Download and prepare the pinned runtime; caller must serialize installs."""
    progress = progress or (lambda *args: None)
    if platform.system() != 'Windows' or platform.machine().upper() not in ASSETS:
        raise ValueError('Automatic Windows runtime installation requires Windows x64.')
    root = Path(root).resolve()
    target = binary(root)
    if target.is_file():
        progress('runtime_ready')
        return target
    arch, expected_size, checksum = ASSETS[platform.machine().upper()]
    base = target.parent.parent
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    if target.parent.exists():
        raise ValueError('Existing runtime installation is incomplete; inspect it before retrying.')
    if shutil.disk_usage(base).free < MIN_FREE:
        raise ValueError('Automatic runtime installation needs at least 13 GiB free disk space.')
    # No pre-existing directory is removed. The caller must enforce one setup
    # at a time and manage interrupted temporary directories safely.
    with tempfile.TemporaryDirectory(prefix='.install-', dir=base) as folder:
        folder = Path(folder)
        archive = folder / 'runtime.zip'
        url = f'https://github.com/ollama/ollama/releases/download/v{VERSION}/ollama-windows-{arch}.zip'
        digest = hashlib.sha256()
        size = 0
        progress('downloading_runtime', 0, expected_size)
        with urllib.request.urlopen(url, timeout=60) as response, archive.open('xb') as out:
            while chunk := response.read(1024 * 1024):
                size += len(chunk)
                if size > expected_size:
                    raise ValueError('Runtime download exceeded the expected size.')
                digest.update(chunk)
                out.write(chunk)
                progress('downloading_runtime', size, expected_size)
        progress('verifying_runtime')
        if size != expected_size or digest.hexdigest() != checksum:
            raise ValueError('Runtime download failed its pinned size or checksum verification.')
        stage = folder / 'unpacked'
        stage.mkdir(mode=0o700)
        progress('extracting_runtime')
        extract_archive(archive, stage)
        exe = stage / 'ollama.exe'
        if not exe.is_file() or exe.is_symlink():
            raise ValueError('Runtime archive did not contain the expected executable.')
        # os.rename cannot replace a non-empty installation on Windows.
        os.rename(stage, target.parent)
    return target


def healthy():
    from http.client import HTTPConnection, HTTPException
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


def serve_child(root):
    """Start a runtime as a descendant of the caller's Windows job."""
    import subprocess
    import time
    if healthy():
        return None
    exe = binary(root)
    if not exe.is_file():
        raise ValueError('Grove Ollama runtime is missing; run chat model setup again.')
    env = os.environ.copy()
    env.update(OLLAMA_HOST='127.0.0.1:11434', OLLAMA_MODELS=str(Path(root).resolve() / 'ollama-models'))
    proc = subprocess.Popen([str(exe), 'serve'], env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        if healthy():
            return proc
        if proc.poll() is not None:
            # A different instance might have won the port race.
            if healthy():
                return None
            raise ValueError('Grove could not start Ollama; port 11434 may be in use.')
        time.sleep(.25)
    proc.terminate()
    proc.wait(timeout=5)
    raise ValueError('Grove Ollama did not become ready.')


_runtime_job = None


def ensure(root):
    """Start a dashboard-owned runtime in a kill-on-close job if needed."""
    global _runtime_job
    if healthy():
        return
    import subprocess
    import sys
    import time
    from windows_job import WindowsJob
    if _runtime_job is not None:
        _runtime_job.close()
        _runtime_job = None
    job = WindowsJob()
    try:
        worker = Path(__file__).with_name('windows_runtime_worker.py')
        process = job.start([sys.executable, str(worker), str(Path(root).resolve())],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.monotonic() + 50
        while time.monotonic() < deadline:
            if healthy():
                _runtime_job = job
                return
            if process.poll() is not None:
                raise ValueError('Grove could not start its local Ollama runtime.')
            time.sleep(.25)
        raise ValueError('Grove Ollama did not become ready.')
    except BaseException:
        job.close()
        raise
