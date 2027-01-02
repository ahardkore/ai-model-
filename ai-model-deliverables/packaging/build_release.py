"""Build a Grove release archive for the updater and the installers.

    python build_release.py --source /path/to/grove-workspace --version 1.0.0 --out releases-build

Collects static and literal deferred imports from dashboard.py, voice_service.py and explicit
worker/CLI entry points, plus required runtime data. Models, the book library, voice models,
experiments and owner settings, inventory or databases are not included -- except that
--with-models bundles the few .grove models a Raspberry Pi Zero W can actually load, so a
downloaded archive is runnable without a checkout to copy them from.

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

ENTRY_POINTS = ['research_runtime_setup','browser_worker','web_document_worker','application_cli','dashboard', 'voice_service', 'grove_update', 'autonomy_admin', 'autonomy_proposals', 'growth_benchmark', 'cluster_worker', 'cluster_setup', 'daily_improvement', 'book_job_worker', 'training_data_worker', 'index_job_worker', 'analysis_job_worker', 'evaluation_job_worker', 'chat_model_worker', 'ollama_launcher', 'studio_train', 'gguf_worker', 'peripheral_process', 'grove_doctor', 'grove_handover', 'coverage_driver', 'fuzz_parsers', 'profile_driver', 'mutation_testing', 'msgpack_codec', 'proptest', 'astdiff', 'refactor', 'depcheck']
BENCH = Path('experiments/ai-model-patch/bench')  # the dashboard puts this folder on sys.path (settings key 'bench')
STATIC = ['dashboard.html', 'commands.json', 'grove.cpp', 'native.cpp', 'improvement.json', 'requirements.txt', 'README.md',
          'countries.json', 'evaluation.jsonl', 'example.txt', 'conversations.jsonl', 'cluster.example.json',
          # The Raspberry Pi Zero W edition: its installer, stdlib-only
          # requirements notes and docs must travel with the same archive.
          'install-zero-w.sh', 'requirements-zero.txt', 'requirements-zero-extras.txt',
          # Optional wake word (Pi 5 and desktop only). Installed by hand; never by the Zero W installer.
          'requirements-wakeword.txt',
          # fetch09 reads releases/v0.9/qwen.json (pinned Qwen3 GGUF parts the
          # Windows installer downloads for embedded chat without Ollama).
          'releases/v0.9/qwen.json']
# packs08 reads packs/catalog.json; fetch11 (imported by teacher11) reads releases/v0.11/coder.json.
# geo32 reads releases/v0.32/atlas.json; web/, docs/ and wiki/ are shipped as trees.
STATIC_TREES = ['packs', 'releases/v0.11', 'releases/v0.32', 'web', 'docs', 'wiki']
EXCLUDE_DIRS = {'experiments', 'releases', 'models', 'data', 'voice-venv', '__pycache__'}


def imports_of(path):
    tree = ast.parse(path.read_text(encoding='utf8', errors='replace'))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {alias.name.split('.')[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module.split('.')[0])
        elif isinstance(node, ast.Call):
            function = node.func
            name = function.id if isinstance(function, ast.Name) else function.attr if isinstance(function, ast.Attribute) else None
            if name in ('DeferredModule', 'import_module', '__import__'):
                value = node.args[0] if node.args else next((item.value for item in node.keywords if item.arg == 'name'), None)
                if isinstance(value, ast.Constant) and isinstance(value.value, str):
                    names.add(value.value.split('.')[0])
    return names


def local_modules(source):
    """Module name -> (path, archive name). Top-level modules, then the bench folder (added to sys.path at run time)."""
    modules = {path.stem: (path, path.name) for path in source.glob('*.py')}
    for bench in (source/BENCH,source/'ai-model-deliverables/experiments-ai-model-patch/bench'):
        for path in bench.glob('*.py') if bench.exists() else []:
            modules.setdefault(path.stem,(path,path.name if path.stem=='grove_update' else f'bench/{path.name}'))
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
        if not path.is_file():
            raise SystemExit(f'missing static runtime file: {name}')
        files.append((path, name))
    for tree in STATIC_TREES:
        for path in sorted((source / tree).rglob('*')):
            if path.is_file() and not (set(path.relative_to(source / tree).parts) & EXCLUDE_DIRS):
                files.append((path, path.relative_to(source).as_posix()))
    missing = [name for name in ENTRY_POINTS if name not in local_modules(source)]
    if missing:
        raise SystemExit(f'missing entry points: {missing}')
    return sorted(set(files), key=lambda item: item[1])


MODEL_SUFFIXES = ('.grove',)
DEFAULT_MAX_MODEL_BYTES = 1_048_576  # pi_zero.MAX_MODEL_BYTES


def model_files(source, names=None, count=3, max_bytes=DEFAULT_MAX_MODEL_BYTES):
    """The models an archive should carry.

    Without names: one model per family, newest version of each, smallest families first, so a
    Zero W gets a few different voices instead of three builds of the same one. Families that do
    not fit are skipped -- bundling is a convenience, not a guarantee. Asking for one by name is
    explicit, so an oversized or missing model there is an error rather than a silent omission.
    """
    folder = Path(source) / 'models'
    if names:
        picked = []
        for name in names:
            path = folder / (name if name.endswith('.grove') else f'{name}.grove')
            if not path.is_file():
                raise SystemExit(f'no such model: models/{path.name}')
            size = path.stat().st_size
            if size > max_bytes:
                raise SystemExit(f'models/{path.name} is {size} bytes, over the {max_bytes}-byte Zero W ceiling '
                                 f'(pi_zero.MAX_MODEL_BYTES); pass --max-model-bytes to override')
            picked.append(path)
    else:
        families = {}
        for path in folder.glob('*.grove'):
            if not path.is_file():
                continue
            match = re.search(r'-v(\d+(?:\.\d+)*)$', path.stem)
            family = path.stem[:match.start()] if match else path.stem
            version = tuple(int(part) for part in match.group(1).split('.')) if match else ()
            if family not in families or version > families[family][0]:
                families[family] = (version, path)
        fitting = [path for _, path in families.values() if path.stat().st_size <= max_bytes]
        # count=0 means every model that fits, not one per family: the Zero W
        # edition ships them all so the board can pick.
        if count <= 0:
            fitting = [path for path in folder.glob('*.grove')
                       if path.is_file() and path.stat().st_size <= max_bytes]
        if not fitting:
            raise SystemExit(f'--with-models found no .grove model of {max_bytes} bytes or less in models/')
        order = sorted(fitting, key=lambda path: path.stat().st_size)
        picked = order if count <= 0 else order[:max(count, 1)]
    return [(path, f'models/{path.name}') for path in sorted(picked, key=lambda path: path.name)]


def _resolve_version(source, version=None):
    """Explicit version wins; otherwise the repo-root VERSION file is the
    single source of truth shared with the installer workflows."""
    if version:
        return version
    path = Path(source) / 'VERSION'
    if path.is_file():
        resolved = path.read_text(encoding='utf8').strip()
        if resolved:
            return resolved
    raise SystemExit('no --version given and no VERSION file at the source root')


def build(source, version=None, out='releases-build', with_models=False, models=None, model_count=3,
          max_model_bytes=DEFAULT_MAX_MODEL_BYTES, prefix='grove'):
    version = _resolve_version(source, version)
    if not re.fullmatch(r'\d+\.\d+\.\d+', version):
        raise SystemExit('version must be MAJOR.MINOR.PATCH')
    source = Path(source).resolve()
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    files = release_files(source)
    bundled = model_files(source, names=models, count=model_count, max_bytes=max_model_bytes) if with_models else []
    files = sorted(set(files + bundled), key=lambda item: item[1])
    archive = out / f'{prefix}-{version}.tar.gz'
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
                    files=len(files) + 1, notes='',
                    models=[name for _, name in bundled])
    (out / f'{prefix}-{version}.manifest.json').write_text(json.dumps(manifest, indent=1), encoding='utf8')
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
    parser.add_argument('--version', default=None, help='MAJOR.MINOR.PATCH (default: source VERSION file)')
    parser.add_argument('--out', type=Path, default=Path('releases-build'))
    parser.add_argument('--with-models', action='store_true',
                        help='bundle .grove models small enough for a Pi Zero W (off by default)')
    parser.add_argument('--models', default='',
                        help='comma-separated model names for --with-models (default: one per family)')
    parser.add_argument('--model-count', type=int, default=3,
                        help='how many models --with-models picks (default 3; 0 = every model that fits)')
    parser.add_argument('--max-model-bytes', type=int, default=DEFAULT_MAX_MODEL_BYTES,
                        help='size ceiling for bundled models (default 1 MiB, the Zero W limit)')
    parser.add_argument('--prefix', default='grove',
                        help='archive name prefix, e.g. grove-zero-w (default grove)')
    args = parser.parse_args()
    archive, manifest = build(args.source, args.version, args.out, with_models=args.with_models,
                              models=[name.strip() for name in args.models.split(',') if name.strip()],
                              model_count=args.model_count, max_model_bytes=args.max_model_bytes,
                              prefix=args.prefix)
    print(json.dumps(dict(archive=str(archive), **manifest), indent=1))
