"""Build a Grove release archive for the updater and the installers.

    python build_release.py --source /path/to/grove-workspace --version 1.0.0 --out releases-build

Collects the modules the app imports (followed from dashboard.py and voice_service.py), the static
files it reads, and grove_update.py. Models, the book library, voice models, experiments and any
settings or databases are never included; they are user data and stay in data/.

Writes:
  grove-<version>.tar.gz   the release (VERSION file and every member at the archive root)
  grove-<version>.manifest.json   version, sha256, size (url filled in when published)
"""
import argparse
import ast
import hashlib
import io
import json
import re
import tarfile
from pathlib import Path

# Worker programs are launched by filename rather than imported; AST traversal
# cannot find them. Their own imports must also be included in the closure.
ENTRY_POINTS = ['dashboard', 'voice_service', 'grove_update', 'job_supervisor',
                'book_job_worker', 'evaluation_job_worker', 'analysis_job_worker',
                'index_job_worker', 'chat_model_worker', 'ollama_launcher',
                'windows_chat_worker', 'windows_runtime_worker']
BENCH = Path('ai-model-deliverables/experiments-ai-model-patch/bench')
STATIC = ['chat.html', 'dashboard.html', 'commands.json', 'grove.cpp', 'native.cpp']
# Read at import time: packs08 reads packs/catalog.json; fetch11 (imported by teacher11, imported by assistant)
# reads releases/v0.11/coder.json.
STATIC_TREES = ['packs', 'releases/v0.11']
EXCLUDE_DIRS = {'experiments', 'releases', 'models', 'data', 'voice-venv', '__pycache__'}


def imports_of(path):
    tree = ast.parse(path.read_text(encoding='utf8', errors='replace'))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {alias.name.split('.')[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module.split('.')[0])
    return names


def local_modules(source):
    """Module name -> (path, archive name). Top-level modules, then the bench folder (added to sys.path at run time)."""
    modules = {path.stem: (path, path.name) for path in source.glob('*.py')}
    bench = source / BENCH
    # The updater is an executable entry point and must be at the release root.
    updater = bench / 'grove_update.py'
    if updater.is_file():
        modules.setdefault('grove_update', (updater, 'grove_update.py'))
    for path in bench.glob('*.py') if bench.exists() else []:
        modules.setdefault(path.stem, (path, f'bench/{path.name}'))
    return modules


def module_closure(source):
    local = local_modules(source)
    seen, todo = set(), list(ENTRY_POINTS)
    while todo:
        name = todo.pop()
        if name in seen or name not in local:
            continue
        seen.add(name)
        todo.extend(imports_of(local[name][0]) & set(local))
    return sorted(local[name] for name in seen)


def release_files(source):
    files = module_closure(source)
    for name in STATIC:
        path = source / name
        if path.exists():
            files.append((path, name))
    for tree in STATIC_TREES:
        for path in sorted((source / tree).rglob('*')):
            if path.is_file() and not (set(path.relative_to(source / tree).parts) & EXCLUDE_DIRS):
                files.append((path, path.relative_to(source).as_posix()))
    missing = [name for name in ENTRY_POINTS if name not in local_modules(source)]
    if missing:
        raise SystemExit(f'missing entry points: {missing}')
    return sorted(set(files), key=lambda item: item[1])


def build(source, version, out):
    if not re.fullmatch(r'\d+\.\d+\.\d+', version):
        raise SystemExit('version must be MAJOR.MINOR.PATCH')
    source = Path(source).resolve()
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    files = release_files(source)
    archive = out / f'grove-{version}.tar.gz'
    names = [name for _, name in files]
    if len(names) != len(set(names)):
        raise SystemExit('duplicate archive names')
    with tarfile.open(archive, 'w:gz', format=tarfile.PAX_FORMAT) as tar:
        version_bytes = f'{version}\n'.encode()
        info = tarfile.TarInfo('VERSION')
        info.size = len(version_bytes)
        info.mtime = 0
        tar.addfile(info, io.BytesIO(version_bytes))
        for path, name in files:
            tar.add(path, arcname=name, recursive=False, filter=_normalise)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    manifest = dict(version=version, url='', sha256=digest, size=archive.stat().st_size,
                    files=len(files) + 1, notes='')
    (out / f'grove-{version}.manifest.json').write_text(json.dumps(manifest, indent=1), encoding='utf8')
    return archive, manifest


def _normalise(info):
    info.mtime = 0
    info.uid = info.gid = 0
    info.uname = info.gname = ''
    info.mode = 0o755 if info.isdir() or info.name.endswith('.sh') else 0o644
    return info


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--version', required=True)
    parser.add_argument('--out', type=Path, default=Path('releases-build'))
    args = parser.parse_args()
    archive, manifest = build(args.source, args.version, args.out)
    print(json.dumps(dict(archive=str(archive), **manifest), indent=1))
