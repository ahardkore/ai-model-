"""Owner-authorized self-replication bundles (foundation audit #191).

Owner-directed change (tranche 10): Grove may replicate itself onto
hosted networks under the same safety acknowledgment that gates REA,
plus the per-invocation installer confirmation. Shape of the capability:

- One explicit target per bundle, and the target host must be on the
  owner-configured allowlist (``GROVE_REPLICATION_HOSTS``, comma
  separated) *and* resolve only to public/global addresses (hosted
  networks; private/loopback targets are refused).
- ``prepare_replica`` builds a deterministic bundle (release files via
  the packaging builder when available, else root modules) with a
  per-file SHA-256 manifest, and records the preparation in the
  hash-chained audit trail. The manifest states ``"propagates": false``
  — a bundle never copies itself further; deployment to the target is
  performed only through the owner's existing cluster/installer paths
  with their own confirmations.
- Nothing here auto-runs, phones home, or creates persistence: it is a
  verified, one-shot deployment package plus its provenance record.
"""
import hashlib
import io
import json
import os
from pathlib import Path
import zipfile

import audit_trail
from web_access import resolve_public

MAX_FILES = 10_000
MAX_TOTAL_BYTES = 256 * 1024 * 1024
_STAMP = (1980, 1, 1, 0, 0, 0)
_MANIFEST_NAME = 'REPLICA_MANIFEST.json'


def allowed_hosts_from_env(environ=None):
    source = os.environ if environ is None else environ
    raw = source.get('GROVE_REPLICATION_HOSTS', '')
    return sorted({part.strip().lower().rstrip('.') for part in str(raw).split(',')
                   if part.strip()})


def _validate_target(host, allowed_hosts):
    if not isinstance(host, str) or not host.strip() or len(host) > 253:
        raise ValueError('Replication target must be a bare hostname.')
    cleaned = host.strip().lower().rstrip('.')
    if not cleaned or '://' in cleaned or '/' in cleaned or ':' in cleaned \
            or '@' in cleaned or any(char.isspace() for char in cleaned):
        raise ValueError('Replication target must be a bare hostname (no scheme, path, port, or credentials).')
    if cleaned not in allowed_hosts:
        raise ValueError('Target %s is not in the GROVE_REPLICATION_HOSTS allowlist.' % cleaned)
    addresses = resolve_public(cleaned)
    return cleaned, list(addresses)


def _default_files(source_root):
    """Release files via the packaging builder when present; else root modules."""
    builder = source_root / 'ai-model-deliverables' / 'packaging' / 'build_release.py'
    if builder.is_file():
        import importlib.util
        spec = importlib.util.spec_from_file_location('grove_build_release', builder)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module.release_files(source_root)
    files = []
    for path in sorted(source_root.glob('*.py')):
        files.append((path, path.name))
    html = source_root / 'dashboard.html'
    if html.is_file():
        files.append((html, 'dashboard.html'))
    web = source_root / 'web'
    if web.is_dir():
        for path in sorted(web.rglob('*')):
            if path.is_file():
                files.append((path, path.relative_to(source_root).as_posix()))
    return files


def _checked_entries(entries):
    if not isinstance(entries, (list, tuple)) or not 1 <= len(entries) <= MAX_FILES:
        raise ValueError('Replication bundle needs 1 to %d files.' % MAX_FILES)
    checked = []
    total = 0
    seen = set()
    for entry in entries:
        if not isinstance(entry, (list, tuple)) or len(entry) != 2:
            raise ValueError('Bundle entries must be (path, archive name) pairs.')
        path, arcname = Path(entry[0]), str(entry[1])
        if (not arcname or arcname.startswith(('/', '\\')) or '\\' in arcname
                or (len(arcname) > 1 and arcname[1] == ':')
                or '..' in Path(arcname).parts):
            raise ValueError('Archive names must be relative and stay inside the bundle.')
        if arcname in seen:
            raise ValueError('Duplicate archive name: %s' % arcname)
        if not path.is_file():
            raise ValueError('Bundle file is missing: %s' % path)
        size = path.stat().st_size
        total += size
        if total > MAX_TOTAL_BYTES:
            raise ValueError('Replication bundle exceeds the total size limit.')
        seen.add(arcname)
        checked.append((path, arcname, size))
    checked.sort(key=lambda item: item[1])
    return checked


def prepare_replica(source_root, target, *, acknowledged, installer_confirmed,
                    allowed_hosts=None, files=None, log_path=None):
    """Build a deterministic replica bundle for one allowlisted hosted target.

    Returns ``(bundle_bytes, manifest)``. Records the preparation in the
    hash-chained audit trail when ``log_path`` is given.
    """
    if acknowledged is not True:
        raise ValueError('Self-replication is locked until the owner records the safety '
                         'acknowledgment (same gate as REA gated operations).')
    if installer_confirmed is not True:
        raise ValueError('Replication is an installer-class action and needs explicit '
                         'per-invocation installer confirmation.')
    allowed = allowed_hosts_from_env() if allowed_hosts is None else [
        str(host).strip().lower().rstrip('.') for host in allowed_hosts]
    host, addresses = _validate_target(target, allowed)
    root = Path(source_root).resolve()
    entries = _checked_entries(files if files is not None else _default_files(root))
    manifest_files = []
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        for path, arcname, size in entries:
            data = path.read_bytes()
            manifest_files.append(dict(name=arcname, sha256=hashlib.sha256(data).hexdigest(),
                                       size=len(data)))
            info = zipfile.ZipInfo(arcname, date_time=_STAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, data)
    manifest = dict(format='grove-replica-v1', target=host, resolved=addresses,
                    propagates=False,
                    files=manifest_files, file_count=len(manifest_files),
                    total_bytes=sum(item['size'] for item in manifest_files))
    manifest_bytes = (json.dumps(manifest, indent=1, sort_keys=True) + '\n').encode('utf-8')
    with zipfile.ZipFile(buffer, 'a', zipfile.ZIP_DEFLATED) as archive:
        info = zipfile.ZipInfo(_MANIFEST_NAME, date_time=_STAMP)
        info.compress_type = zipfile.ZIP_DEFLATED
        archive.writestr(info, manifest_bytes)
    bundle = buffer.getvalue()
    if log_path is not None:
        audit_trail.AuditTrail(log_path).append(dict(
            event='replica_prepared', target=host,
            bundle_sha256=hashlib.sha256(bundle).hexdigest(),
            files=len(manifest_files)))
    return bundle, manifest


def _write_private(target,data):
    fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as stream:
        stream.write(data)
    try:os.chmod(target,0o600)
    except OSError:pass


def write_replica(path, source_root, target, **kwargs):
    """Prepare and write a replica bundle (mode 0600); return its record."""
    bundle, manifest = prepare_replica(source_root, target, **kwargs)
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    _write_private(dest,bundle)
    return dict(name=dest.name, size=len(bundle),
                sha256=hashlib.sha256(bundle).hexdigest(),
                target=manifest['target'], files=manifest['file_count'],
                total_bytes=manifest['total_bytes'])
