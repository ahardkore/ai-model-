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


def binary(root):
    return Path(root) / 'ollama-runtime' / VERSION / 'bin' / 'ollama'


def install(root, progress=None):
    progress = progress or (lambda *args: None)
    if platform.system() != 'Linux' or platform.machine() not in ASSETS:
        raise ValueError('Automatic Ollama installation supports Linux x86-64 and ARM64 only.')
    root = Path(root).resolve()
    target = binary(root)
    if target.is_file() and os.access(target, os.X_OK):
        progress('runtime_ready')
        return target
    arch, expected_size, checksum = ASSETS[platform.machine()]
    base = target.parent.parent.parent
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Only this setup worker can install; clean leftovers from interrupted attempts.
    for old in base.glob('.install-*'):
        if old.is_dir() and not old.is_symlink():
            shutil.rmtree(old)
    if shutil.disk_usage(base).free < 13 * 1024**3:
        raise ValueError('Automatic runtime installation needs at least 13 GiB free disk space.')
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
        env = os.environ.copy()
        env.setdefault('OLLAMA_NUM_PARALLEL', '1')
        env.setdefault('OLLAMA_MAX_LOADED_MODELS', '1')
        env.update(OLLAMA_HOST='127.0.0.1:11434', OLLAMA_MODELS=str(root / 'ollama-models'))
        # The dashboard owns and stops its process on exit. A setup worker will
        # also stop its own process after the pull completes.
        launcher = Path(__file__).with_name('ollama_launcher.py')
        _proc = subprocess.Popen([sys.executable, str(launcher), str(os.getpid()), str(exe), 'serve'],
                                 env=env, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            if _proc.poll() is not None:
                raise ValueError('Grove could not start Ollama; port 11434 may be in use.')
            if healthy():
                return
            time.sleep(.25)
        stop()
        raise ValueError('Grove Ollama did not become ready.')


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
