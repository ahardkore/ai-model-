"""Build the larger char-level corpus used by the scale benchmark.

Sources (all local, no network):
  * the Python standard library's own ``.py`` files (site-packages excluded),
  * this repository's Markdown, text and reStructuredText documentation.

Each source file becomes one shard ``<root>/train/*.txt`` or ``<root>/val/*.txt``.
The split is decided per file by ``sha256(relative path) % 10 == 0`` (validation),
so a file keeps its split when the corpus grows, and no held-out text is shared with
training. Only UTF-8 files that decode cleanly and contain no NUL byte are used.

The shards live outside Git (default ``experiments/ai-model-patch/data/``, ignored).
``bench/corpus_manifest.json`` records every source path, size and SHA-256 so a reader
can rebuild the same shards or detect a different Python or checkout.

Usage:
    python bench/corpus_large.py                # build into the default data dir
    python bench/corpus_large.py --verify       # check shards against the manifest
"""
import argparse
import hashlib
import json
import platform
import shutil
import sys
import sysconfig
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
DEFAULT_OUT = HERE.parent / 'data' / 'large-corpus'
MANIFEST = HERE / 'corpus_manifest.json'
DOC_SUFFIXES = ('.md', '.txt', '.rst')
EXCLUDED_PARTS = {'site-packages', 'dist-packages', '__pycache__'}


def stdlib_sources(stdlib):
    for path in sorted(Path(stdlib).rglob('*.py')):
        if not EXCLUDED_PARTS & set(path.relative_to(stdlib).parts):
            yield 'stdlib', path, Path(stdlib)


def repo_sources(repo):
    skip = {'.git', 'data', 'node_modules'}
    for path in sorted(Path(repo).rglob('*'), key=lambda p: p.as_posix()):
        rel = path.relative_to(repo)
        if not path.is_file() or skip & set(rel.parts) or path.suffix not in DOC_SUFFIXES:
            continue
        if rel.parts[:2] == ('experiments', 'ai-model-patch') and rel.parts[2:3] == ('data',):
            continue
        yield 'repo', path, Path(repo)


def split_of(key):
    digest = hashlib.sha256(key.encode('utf8')).digest()
    return 'val' if int.from_bytes(digest[:4], 'big') % 10 == 0 else 'train'


def read_clean(path):
    raw = path.read_bytes()
    if b'\x00' in raw:
        return None
    try:
        return raw.decode('utf8')
    except UnicodeDecodeError:
        return None


def build(out, stdlib=None, repo=REPO):
    stdlib = stdlib or sysconfig.get_paths()['stdlib']
    entries, skipped = [], 0
    for origin, path, base in [*stdlib_sources(stdlib), *repo_sources(repo)]:
        rel = path.relative_to(base).as_posix()
        key = f'{origin}/{rel}'
        text = read_clean(path)
        if not text:
            skipped += 1
            continue
        split = split_of(key)
        name = key.replace('/', '__')
        entries.append(dict(source=key, split=split, shard=f'{split}/{name}.txt', bytes=len(text.encode('utf8')),
                            characters=len(text), sha256=hashlib.sha256(text.encode('utf8')).hexdigest()))
        target = out / split / f'{name}.txt'
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding='utf8', newline='\n')
    for split in ('train', 'val'):
        for stale in (out / split).glob('*.txt'):
            if stale.name not in {e['shard'].split('/')[1] for e in entries if e['split'] == split}:
                stale.unlink()
    return dict(
        python=platform.python_version(), implementation=platform.python_implementation(),
        stdlib=Path(stdlib).name, rule='sha256(source) first 4 bytes, big-endian, % 10 == 0 -> val',
        skipped_undecodable=skipped,
        totals={split: dict(files=sum(e['split'] == split for e in entries),
                            bytes=sum(e['bytes'] for e in entries if e['split'] == split),
                            characters=sum(e['characters'] for e in entries if e['split'] == split))
                for split in ('train', 'val')},
        entries=entries,
    )


def verify(out, manifest):
    problems = []
    for entry in manifest['entries']:
        path = out / entry['shard']
        if not path.exists():
            problems.append(f"missing {entry['shard']}")
            continue
        if hashlib.sha256(path.read_bytes()).hexdigest() != entry['sha256']:
            problems.append(f"changed {entry['shard']}")
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--out', type=Path, default=DEFAULT_OUT)
    parser.add_argument('--manifest', type=Path, default=MANIFEST)
    parser.add_argument('--verify', action='store_true', help='Check existing shards against the manifest')
    args = parser.parse_args()
    if args.verify:
        manifest = json.loads(args.manifest.read_text(encoding='utf8'))
        problems = verify(args.out, manifest)
        print('verified' if not problems else '\n'.join(problems))
        sys.exit(1 if problems else 0)
    if args.out.exists():
        shutil.rmtree(args.out / 'train', ignore_errors=True)
        shutil.rmtree(args.out / 'val', ignore_errors=True)
    manifest = build(args.out)
    args.manifest.write_text(json.dumps(manifest, indent=1, ensure_ascii=True) + '\n', encoding='utf8')
    print(json.dumps(manifest['totals'], indent=1))
    print(f"{len(manifest['entries'])} shards written to {args.out}")


if __name__ == '__main__':
    main()
