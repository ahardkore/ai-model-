"""Add a text you supply to the Grove library so it can be searched and cited.

    python bench/library_learn.py add my-notes.txt --title "My notes on rainwater" --subject homesteading
    python bench/library_learn.py list

The text is copied into ``<library>/user/`` and listed in ``<library>/user_manifest.json``.
``library_search.py`` reads both manifests, so the new text is searchable and cited immediately.
Exact duplicates (same bytes) are refused.

No content screening is done here. Safety gates are not decided yet; that is a separate decision.

Training: this tool does not train anything. A model can be resumed on a grown corpus with
``tiny.py`` only when every new character already exists in its vocabulary; otherwise the model
must be trained again from scratch.
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_LIBRARY = HERE.parent / 'data' / 'public-corpus'
SUBJECTS = ['literature', 'history', 'military', 'medical', 'survival', 'homesteading', 'theology', 'encyclopedia',
            'self-reliance', 'user']


def load_manifest(library):
    path = Path(library) / 'user_manifest.json'
    if path.exists():
        return json.loads(path.read_text(encoding='utf8'))
    return {'sources': []}


def save_manifest(library, manifest):
    (Path(library) / 'user_manifest.json').write_text(json.dumps(manifest, indent=1), encoding='utf8')


def add(library, path, title, subject, license_note):
    library = Path(library)
    source = Path(path)
    if subject not in SUBJECTS:
        raise SystemExit(f"subject must be one of: {', '.join(SUBJECTS)}")
    text = source.read_text(encoding='utf8', errors='strict')
    digest = hashlib.sha256(text.encode('utf8')).hexdigest()
    manifest = load_manifest(library)
    if any(entry['sha256'] == digest for entry in manifest['sources']):
        raise SystemExit('This exact text is already in the library.')
    slug = re.sub(r'[^a-z0-9]+', '-', title.lower()).strip('-') or 'user-text'
    shard = f"user/{slug}-{digest[:8]}.txt"
    (library / shard).parent.mkdir(parents=True, exist_ok=True)
    (library / shard).write_text(text, encoding='utf8')
    manifest['sources'].append(dict(id=f'user-{digest[:8]}', title=title, subject=subject,
                                    license=license_note, shard=shard, characters=len(text), sha256=digest,
                                    origin=str(source.name)))
    save_manifest(library, manifest)
    return manifest['sources'][-1]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--library', type=Path, default=DEFAULT_LIBRARY)
    sub = parser.add_subparsers(dest='command', required=True)
    add_p = sub.add_parser('add')
    add_p.add_argument('file', type=Path)
    add_p.add_argument('--title', required=True)
    add_p.add_argument('--subject', required=True, choices=SUBJECTS)
    add_p.add_argument('--license', default='supplied by the user; check the right to use it')
    sub.add_parser('list')
    args = parser.parse_args()
    if args.command == 'add':
        entry = add(args.library, args.file, args.title, args.subject, args.license)
        print(f"added {entry['id']}: {entry['title']} ({entry['characters']:,} characters) -> {entry['shard']}")
    else:
        for entry in load_manifest(args.library)['sources']:
            print(f"{entry['id']}\t{entry['subject']}\t{entry['title']}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
