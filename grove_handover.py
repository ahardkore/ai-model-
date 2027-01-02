"""Move a Grove installation to another machine (cold handover).

Grove does not migrate while it is running: a live dashboard holds open
SQLite databases, listeners and in-flight jobs, and copying state from
underneath it risks corruption. The supported move is a short, verified
cold handover:

1. Stop the Grove dashboard on the old main machine.
2. ``python grove_handover.py export BUNDLE`` — writes a checksummed
   bundle containing the program configuration files and a copy of the
   whole data folder (``data_root``: applications, documents index,
   chat history, job folders, improvement state). Model weights
   (``*.gguf`` and friends) and dashboard backup folders are excluded.
   Secret values in the
   settings ``environment`` section are redacted in the bundle; the
   cluster inventory is copied as-is because it stores token *names*,
   never token values.
3. Copy BUNDLE to the new machine (USB drive, ``scp``, ...).
4. Install Grove there, then
   ``python grove_handover.py verify BUNDLE`` and
   ``python grove_handover.py restore BUNDLE``.
5. Start the dashboard on the new machine. It is the main machine now;
   the previous main can be enrolled as a worker there if it stays in
   the cluster.

Restore never destroys silently: a non-empty target data folder or a
bundle that fails verification stops the restore unless ``--force`` is
given, and any replaced configuration file is first kept beside the
original as ``<name>.pre-handover``.
"""

import argparse
import hashlib
import json
import re
import shutil
import sqlite3
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent

CONFIG_FILES = ('settings.json', 'improvement.json', 'commands.json', 'cluster.json')
# Environment values that are secrets in settings.json (the settings panel
# stores them as plain values in a private file). They are nulled in the
# bundle so a handover bundle can be carried or backed up freely; the
# operator re-enters them on the new machine.
SECRET_ENVIRONMENT_KEYS = ('GROVE_PREVIEW_TOKEN', 'GROVE_BRAVE_SEARCH_KEY')
SKIP_SUFFIXES = {'.lock'}       # transient mutex files, recreated on demand
SKIP_DIRS = {'__pycache__', '.rollback'}
# Model weights are large, replaceable downloads — never bundle them.
WEIGHT_SUFFIXES = {'.gguf', '.ggml', '.safetensors', '.tflite', '.npz',
                   '.onnx', '.pt', '.pth', '.ckpt', '.sft', '.mar'}
BACKUP_DIR_NAME = 'backups'     # dashboard-managed backup zips/staging
# SQLite databases are snapshotted with the backup API, never copied byte by
# byte: a live WAL database keeps recent commits in its -wal file, and a copy
# taken between a checkpoint and a write can open cleanly yet lack tables.
SQLITE_DB_SUFFIXES = {'.db', '.sqlite', '.sqlite3'}
SQLITE_SIDECAR_SUFFIXES = ('-wal', '-shm', '-journal')
SQLITE_HEADER = b'SQLite format 3\x00'


class HandoverError(ValueError):
    """Refusal with an operator-readable reason (exit code 1)."""


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for chunk in iter(lambda: handle.read(65536), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _default_data_root(program_dir):
    """The data folder for ``program_dir`` (settings.json data_root wins)."""
    try:
        from user_settings import data_root_path
        return Path(data_root_path(program_dir))
    except Exception:
        return Path(program_dir) / 'grove-data'


def _version_of(program_dir):
    try:
        return (Path(program_dir) / 'VERSION').read_text().strip() or 'unknown'
    except OSError:
        return 'unknown'


def _redact_settings(data):
    """Copy of settings.json data with secret environment values nulled."""
    cleaned = json.loads(json.dumps(data))
    redacted = []
    environment = cleaned.get('environment') if isinstance(cleaned, dict) else None
    if isinstance(environment, dict):
        for key in SECRET_ENVIRONMENT_KEYS:
            if environment.get(key) not in (None, ''):
                environment[key] = None
                redacted.append(key)
    return cleaned, redacted


def _is_live_sidecar(path):
    """True for a SQLite -wal/-shm/-journal file whose database sits beside it."""
    for suffix in SQLITE_SIDECAR_SUFFIXES:
        if path.name.endswith(suffix):
            return path.with_name(path.name[:-len(suffix)]).is_file()
    return False


def _is_sqlite_database(path):
    """A SQLite database by suffix and by its file header, not by name alone."""
    if path.suffix.lower() not in SQLITE_DB_SUFFIXES:
        return False
    try:
        with path.open('rb') as handle:
            return handle.read(len(SQLITE_HEADER)) == SQLITE_HEADER
    except OSError:
        return False


def _database_problems(path):
    """Read-only integrity and foreign-key checks; an empty list means sound."""
    try:
        conn = sqlite3.connect(f'{Path(path).resolve().as_uri()}?mode=ro', uri=True, timeout=5)
    except sqlite3.Error as error:
        return [f'cannot open as a SQLite database: {error}']
    problems = []
    try:
        integrity = [row[0] for row in conn.execute('PRAGMA integrity_check')]
        if integrity != ['ok']:
            problems.append(f'integrity_check failed: {integrity[0] if integrity else "no result"}')
        elif conn.execute('PRAGMA foreign_key_check').fetchall():
            problems.append('foreign_key_check found violations')
    except sqlite3.Error as error:
        problems.append(f'SQLite error during checks: {error}')
    finally:
        conn.close()
    return problems


def snapshot_database(source, target):
    """Write a consistent, self-contained copy of one live SQLite database.

    The backup API reads a point-in-time image even while the app writes. The
    copy is switched to rollback-journal mode so it needs no -wal/-shm beside
    it. Raises HandoverError when the source cannot be read.
    """
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        src = sqlite3.connect(f'{Path(source).resolve().as_uri()}?mode=ro', uri=True, timeout=30)
    except sqlite3.Error as error:
        raise HandoverError(f'cannot open {Path(source).name} for a consistent copy: {error}') from error
    try:
        dst = sqlite3.connect(target)
        try:
            src.backup(dst)
            dst.execute('PRAGMA journal_mode=DELETE').fetchone()
        finally:
            dst.close()
    except sqlite3.Error as error:
        target.unlink(missing_ok=True)
        raise HandoverError(f'cannot snapshot {Path(source).name}: {error}') from error
    finally:
        src.close()


def _collect_data_files(data_root):
    """(pairs, skipped, excluded_weights) for bundling data_root."""
    data_root = Path(data_root)
    found, skipped, weights = [], 0, 0
    if not data_root.is_dir():
        return found, skipped, weights
    for path in sorted(data_root.rglob('*')):
        relative = path.relative_to(data_root)
        if relative.parts[:1] == (BACKUP_DIR_NAME,):
            if path.is_file():
                skipped += 1
            continue
        if any(part in SKIP_DIRS for part in relative.parts):
            if path.is_file():
                skipped += 1
            continue
        if path.is_dir():
            continue
        if path.suffix.lower() in SKIP_SUFFIXES or _is_live_sidecar(path):
            skipped += 1
            continue
        if path.suffix.lower() in WEIGHT_SUFFIXES:
            weights += 1
            continue
        found.append((relative.as_posix(), path))
    return found, skipped, weights


def build_bundle(program_dir, data_root, out_dir):
    """Write the handover bundle; returns the manifest dict."""
    program_dir, data_root, out_dir = Path(program_dir), Path(data_root), Path(out_dir)
    if out_dir.exists() and any(out_dir.iterdir()):
        raise HandoverError(f'{out_dir} already exists and is not empty')
    (out_dir / 'config').mkdir(parents=True, exist_ok=True)
    (out_dir / 'data').mkdir(parents=True, exist_ok=True)
    manifest = {
        'grove_version': _version_of(program_dir),
        'exported_at': datetime.now(timezone.utc).isoformat(),
        'source_data_root': str(data_root),
        'config_files': {},
        'data_files': {},
        'redacted_environment': [],
        'skipped_files': 0,
        'excluded_weights': 0,
        'data_bytes': 0,
    }
    for name in CONFIG_FILES:
        source = program_dir / name
        if not source.is_file():
            continue
        target = out_dir / 'config' / name
        if name == 'settings.json':
            try:
                data = json.loads(source.read_text())
            except (OSError, ValueError) as error:
                raise HandoverError(f'cannot bundle settings.json: {error}') from error
            cleaned, redacted = _redact_settings(data)
            manifest['redacted_environment'] = redacted
            target.write_text(json.dumps(cleaned, indent=2) + '\n')
        else:
            shutil.copy2(source, target)
        manifest['config_files'][name] = sha256_of(target)
    files, skipped, weights = _collect_data_files(data_root)
    manifest['skipped_files'] = skipped
    manifest['excluded_weights'] = weights
    try:
        for relative, source in files:
            target = out_dir / 'data' / relative
            if _is_sqlite_database(source):
                snapshot_database(source, target)
                problems = _database_problems(target)
                if problems:
                    raise HandoverError(f'{relative} is not sound, so no bundle was written: '
                                        + '; '.join(problems))
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
            manifest['data_files'][relative] = sha256_of(target)
            manifest['data_bytes'] += target.stat().st_size
    except HandoverError:
        shutil.rmtree(out_dir, ignore_errors=True)  # never leave a partial bundle behind
        raise
    (out_dir / 'manifest.json').write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n')
    return manifest


def verify_bundle(bundle_dir):
    """Re-checksum every bundled file against the manifest."""
    bundle_dir = Path(bundle_dir)
    manifest_path = bundle_dir / 'manifest.json'
    if not manifest_path.is_file():
        raise HandoverError(f'no manifest.json in {bundle_dir} — is that a handover bundle?')
    try:
        manifest = json.loads(manifest_path.read_text())
    except (OSError, ValueError) as error:
        raise HandoverError(f'manifest.json is unreadable: {error}') from error
    problems, expected = [], set()
    for section, folder in (('config_files', 'config'), ('data_files', 'data')):
        for relative, digest in (manifest.get(section) or {}).items():
            expected.add(f'{folder}/{relative}')
            path = bundle_dir / folder / relative
            if not path.is_file():
                problems.append(f'missing {folder}/{relative}')
            elif sha256_of(path) != digest:
                problems.append(f'checksum mismatch {folder}/{relative}')
    # Checksums only prove a copy matches itself, so also check the databases.
    for relative in (manifest.get('data_files') or {}):
        path = bundle_dir / 'data' / relative
        if not path.is_file() or path.suffix.lower() not in SQLITE_DB_SUFFIXES:
            continue
        if not _is_sqlite_database(path):
            problems.append(f'data/{relative}: not a SQLite database')
            continue
        problems.extend(f'data/{relative}: {problem}' for problem in _database_problems(path))
    warnings = []
    for folder in ('config', 'data'):
        base = bundle_dir / folder
        if base.is_dir():
            for path in sorted(base.rglob('*')):
                if path.is_file():
                    rel = f"{folder}/{path.relative_to(base).as_posix()}"
                    if rel not in expected:
                        warnings.append(f'not in manifest: {rel}')
    return {'ok': not problems, 'problems': problems, 'warnings': warnings,
            'manifest': manifest}


def restore_bundle(bundle_dir, program_dir, data_root, force=False):
    """Install a verified bundle into ``program_dir`` / ``data_root``."""
    bundle_dir = Path(bundle_dir)
    program_dir = Path(program_dir)
    data_root = Path(data_root)
    check = verify_bundle(bundle_dir)
    if not check['ok'] and not force:
        raise HandoverError('bundle failed verification (fix the copy, or use --force): '
                            + '; '.join(check['problems'][:3]))
    manifest = check['manifest']
    existing = [p for p in data_root.rglob('*') if p.is_file()] if data_root.is_dir() else []
    if existing and not force:
        raise HandoverError(f'data folder {data_root} already holds {len(existing)} file(s); '
                            'restore into an empty folder or pass --force')
    copied = 0
    for relative in (manifest.get('data_files') or {}):
        source = bundle_dir / 'data' / relative
        if not source.is_file():
            continue
        target = data_root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        copied += 1
    backups = []
    for name in (manifest.get('config_files') or {}):
        source = bundle_dir / 'config' / name
        if not source.is_file():
            continue
        target = program_dir / name
        if target.is_file() and target.read_bytes() != source.read_bytes():
            backup = target.with_name(target.name + '.pre-handover')
            shutil.copy2(target, backup)
            backups.append(str(backup))
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    cleared = False
    settings_path = program_dir / 'settings.json'
    if settings_path.is_file():
        try:
            data = json.loads(settings_path.read_text())
        except (OSError, ValueError):
            data = None
        if isinstance(data, dict) and 'coordinator_machine' in data:
            del data['coordinator_machine']  # this machine is the main now
            settings_path.write_text(json.dumps(data, indent=2) + '\n')
            cleared = True
    return {'restored_data_files': copied, 'config_backups': backups,
            'designation_cleared': cleared,
            'redacted_environment': manifest.get('redacted_environment') or [],
            'verification_problems': check['problems']}


def zip_bundle(bundle_dir, zip_path):
    """Write bundle_dir as a deflated zip; return the zip size in bytes."""
    bundle_dir, zip_path = Path(bundle_dir), Path(zip_path)
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(bundle_dir.rglob('*')):
            if path.is_file():
                archive.write(path, path.relative_to(bundle_dir).as_posix())
    return zip_path.stat().st_size


def extract_bundle_zip(zip_path, dest_dir):
    """Safely unpack a backup zip into a new/empty dest_dir."""
    zip_path, dest_dir = Path(zip_path), Path(dest_dir)
    if dest_dir.exists() and any(dest_dir.iterdir()):
        raise HandoverError(f'{dest_dir} already exists and is not empty')
    try:
        archive = zipfile.ZipFile(zip_path)
    except (OSError, zipfile.BadZipFile) as error:
        raise HandoverError(f'cannot read backup zip: {error}') from error
    members = archive.infolist()
    if len(members) > 10000:
        raise HandoverError('backup zip has too many files (limit 10000)')
    total = 0
    for info in members:
        name = info.filename
        if name.startswith(('/', '\\')) or '\\' in name or '..' in Path(name).parts \
                or re.match(r'^[A-Za-z]:', name):
            raise HandoverError(f'unsafe path in backup zip: {name!r}')
        if info.file_size > 512 * 1024 * 1024:
            raise HandoverError(f'backup zip entry too large: {name}')
        total += info.file_size
        if total > 2 * 1024 * 1024 * 1024:
            raise HandoverError('backup zip uncompressed size exceeds 2 GiB')
    dest_dir.mkdir(parents=True, exist_ok=True)
    archive.extractall(dest_dir)
    if not (dest_dir / 'manifest.json').is_file():
        raise HandoverError('backup zip has no manifest.json — is that a Grove backup?')
    return dest_dir


def create_backup_zip(program_dir, data_root, backups_dir, keep=3):
    """Build a timestamped backup zip under backups_dir; rotate old ones.

    Returns (zip_path, manifest). Builds in a staging folder inside
    backups_dir (itself excluded from collection), zips it, and keeps
    only the newest ``keep`` grove-backup-*.zip files.
    """
    backups_dir = Path(backups_dir)
    backups_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    staging = backups_dir / ('.staging-' + stamp)
    try:
        manifest = build_bundle(program_dir, data_root, staging)
        zip_path = backups_dir / ('grove-backup-' + stamp + '.zip')
        zip_bundle(staging, zip_path)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    existing = sorted(backups_dir.glob('grove-backup-*.zip'), key=lambda p: p.name)
    for old in (existing[:-keep] if keep else []):
        old.unlink(missing_ok=True)
    return zip_path, manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--program-dir', type=Path, default=HERE,
                        help='Grove program folder (default: this file\'s folder)')
    sub = parser.add_subparsers(dest='command', required=True)
    p_export = sub.add_parser('export', help='bundle config + data folder into BUNDLE')
    p_export.add_argument('bundle', type=Path)
    p_export.add_argument('--data-root', type=Path, default=None,
                          help='data folder to bundle (default: settings.json data_root)')
    p_verify = sub.add_parser('verify', help='checksum-check a bundle')
    p_verify.add_argument('bundle', type=Path)
    p_restore = sub.add_parser('restore', help='install a bundle on this machine')
    p_restore.add_argument('bundle', type=Path)
    p_restore.add_argument('--data-root', type=Path, default=None,
                           help='where restored data goes (default: this machine\'s data_root)')
    p_restore.add_argument('--force', action='store_true',
                           help='restore despite verification problems or a non-empty data folder')
    args = parser.parse_args(argv)
    program_dir = args.program_dir.resolve()
    try:
        if args.command == 'export':
            data_root = (args.data_root or _default_data_root(program_dir)).resolve()
            print('Note: stop the Grove dashboard first if it is running — '
                  'bundled files must not change during the copy.')
            manifest = build_bundle(program_dir, data_root, args.bundle)
            print(f"Bundle written: {args.bundle}")
            print(f"  config files: {len(manifest['config_files'])}, "
                  f"data files: {len(manifest['data_files'])} ({manifest['data_bytes']} bytes), "
                  f"skipped transient files: {manifest['skipped_files']}")
            print(f"  excluded model weights: {manifest.get('excluded_weights', 0)}")
            if manifest['redacted_environment']:
                print('  redacted secrets (re-enter them after restore): '
                      + ', '.join(manifest['redacted_environment']))
        elif args.command == 'verify':
            result = verify_bundle(args.bundle)
            for warning in result['warnings']:
                print(f'Warning: {warning}')
            if result['ok']:
                print(f"Bundle OK: {args.bundle} "
                      f"({len(result['manifest'].get('data_files') or {})} data files verified)")
            else:
                for problem in result['problems']:
                    print(f'Problem: {problem}')
                return 1
        else:
            data_root = (args.data_root or _default_data_root(program_dir)).resolve()
            result = restore_bundle(args.bundle, program_dir, data_root, force=args.force)
            print(f"Restored {result['restored_data_files']} data files into {data_root}")
            for backup in result['config_backups']:
                print(f'  previous config kept as {backup}')
            if result['designation_cleared']:
                print('  main-machine designation cleared: this machine is main now')
            if result['redacted_environment']:
                print('  re-enter the redacted secrets in settings.json '
                      'environment: ' + ', '.join(result['redacted_environment']))
            if result['verification_problems']:
                print('  WARNING: bundle had verification problems; restored anyway (--force)')
            print('Next: start the dashboard here (python dashboard.py). '
                  'Enroll the previous main as a worker if it stays in the cluster.')
    except HandoverError as error:
        print(f'Error: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
