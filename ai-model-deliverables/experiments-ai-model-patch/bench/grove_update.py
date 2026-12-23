"""Grove updates: check for a release, install it with approval, roll back.

Layout under the install root:
  versions/<version>/   the code for one release (replaced by installing a new version)
  current               symlink to the active version (launchers run from here)
  data/                 user data: settings, databases, models, library. Never overwritten.
  updates/              downloaded archives, state.json and updates.log

Each version folder links the DATA_ITEMS names to data/, so an update changes code only.

Nothing is downloaded or installed unless the owner approves that exact version on this call
(install --approve VERSION). Every update needs its own approval; there is no standing or automatic install. The manifest is a JSON file at the configured URL:
  {"version": "1.2.0", "url": "https://.../grove-1.2.0.tar.gz", "sha256": "...", "size": 1234}

Updates use POSIX symlinks. On Windows this module refuses to install until Windows linking is added.

Command line (run inside the install root, from the current version folder or the root):
  python grove_update.py status
  python grove_update.py check  --manifest URL
  python grove_update.py install --manifest URL --approve 1.0.1
  python grove_update.py rollback
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tarfile
import time
import urllib.request
from pathlib import Path

DATA_ITEMS = ['settings.json', 'assistant.db', 'packs.db', 'models', 'training.log',
              'conversations.jsonl', 'settings_changes.log', 'cluster.json', 'data']
SEMVER = re.compile(r'^(\d+)\.(\d+)\.(\d+)$')
MAX_BYTES = 400 * 1024 * 1024


class UpdateError(Exception):
    """A failed update step. The message is safe to show the owner."""


class ConsentRequired(UpdateError):
    """Installing needs the owner's explicit approval."""


def parse_version(text):
    match = SEMVER.match(str(text or ''))
    if not match:
        raise UpdateError(f'version {text!r} is not MAJOR.MINOR.PATCH')
    return tuple(int(part) for part in match.groups())


class Updater:
    def __init__(self, root, manifest_url='', allow_http=False, opener=urllib.request.urlopen):
        self.root = Path(root).resolve()
        self.manifest_url = manifest_url or ''
        self.allow_http = allow_http
        self.opener = opener
        self.versions = self.root / 'versions'
        self.current = self.root / 'current'
        self.data = self.root / 'data'
        self.updates = self.root / 'updates'
        self.state_path = self.updates / 'state.json'
        self.log_path = self.updates / 'updates.log'

    # --- state and logging -------------------------------------------------
    def state(self):
        if self.state_path.exists():
            return json.loads(self.state_path.read_text(encoding='utf8'))
        return {'current': None, 'previous': None}

    def _save_state(self, state):
        self.updates.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix('.tmp')
        tmp.write_text(json.dumps(state, indent=1), encoding='utf8')
        os.replace(tmp, self.state_path)

    def _log(self, event, **fields):
        self.updates.mkdir(parents=True, exist_ok=True)
        line = dict(time=time.strftime('%Y-%m-%dT%H:%M:%S%z'), event=event, **fields)
        with self.log_path.open('a', encoding='utf8') as stream:
            stream.write(json.dumps(line, ensure_ascii=False) + '\n')

    def installed_version(self):
        if self.current.is_symlink() or self.current.exists():
            return Path(os.path.realpath(self.current)).name
        return self.state().get('current')

    def status(self):
        return dict(installed=self.installed_version(), previous=self.state().get('previous'),
                    manifest_configured=bool(self.manifest_url))

    # --- check -------------------------------------------------------------
    def _fetch(self, url, limit=1024 * 1024):
        if not (url.startswith('https://') or (self.allow_http and url.startswith('http://'))):
            raise UpdateError('the update URL must use https')
        with self.opener(url, timeout=30) as response:
            body = response.read(limit + 1)
        if len(body) > limit:
            raise UpdateError('the manifest is larger than 1 MB')
        return body

    def check(self):
        if not self.manifest_url:
            raise UpdateError('no update source is configured (settings.json "updates" / manifest URL)')
        manifest = json.loads(self._fetch(self.manifest_url).decode('utf8'))
        for key in ('version', 'url', 'sha256', 'size'):
            if key not in manifest:
                raise UpdateError(f'manifest has no {key}')
        latest = parse_version(manifest['version'])
        installed = self.installed_version()
        newer = installed is None or latest > parse_version(installed)
        result = dict(installed=installed, available=manifest['version'], newer=newer,
                      size=manifest['size'], notes=manifest.get('notes', ''))
        self._log('check', **{k: result[k] for k in ('installed', 'available', 'newer')})
        return result, manifest

    # --- install -----------------------------------------------------------
    def install(self, approved_version=None):
        """Install the release the owner approved. Each update needs its own approval: approved_version must
        be the exact version the manifest offers right now. Approving one version does not approve the next."""
        if os.name == 'nt':
            raise UpdateError('updates are not supported on Windows yet; reinstall with the Windows installer')
        result, manifest = self.check()
        if not result['newer']:
            return dict(status='up-to-date', version=result['installed'])
        version = manifest['version']
        if not approved_version:
            raise ConsentRequired(f'installing needs the owner to approve version {version}: run install --approve {version}')
        if str(approved_version).strip() != version:
            raise ConsentRequired(f'approval is for {approved_version!r} but the manifest offers {version}; approve {version} to install it')
        target = self.versions / version
        if target.exists():
            raise UpdateError(f'version {version} is already in versions/; remove it before reinstalling')
        if int(manifest['size']) > MAX_BYTES:
            raise UpdateError('the update is larger than 400 MB')
        archive = self.updates / f'grove-{version}.tar.gz'
        self._download(manifest, archive)
        partial = self.versions / f'.{version}.partial'
        if partial.exists():
            shutil.rmtree(partial)
        try:
            _extract_safely(archive, partial)
            if not (partial / 'dashboard.py').exists():
                raise UpdateError('the archive does not contain dashboard.py')
            partial.rename(target)
        except Exception:
            shutil.rmtree(partial, ignore_errors=True)
            raise
        self._activate(version)
        self._log('install', version=version, previous=result['installed'])
        return dict(status='installed', version=version, previous=result['installed'])

    def _download(self, manifest, archive):
        url = manifest['url']
        if not (url.startswith('https://') or (self.allow_http and url.startswith('http://'))):
            raise UpdateError('the archive URL must use https')
        archive.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256()
        size = 0
        with self.opener(url, timeout=120) as response, archive.open('wb') as out:
            while True:
                chunk = response.read(1024 * 256)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_BYTES:
                    out.close()
                    archive.unlink(missing_ok=True)
                    raise UpdateError('the download is larger than 400 MB')
                digest.update(chunk)
                out.write(chunk)
        if size != int(manifest['size']) or digest.hexdigest() != manifest['sha256'].lower():
            archive.unlink(missing_ok=True)
            raise UpdateError('the download does not match the manifest (size or sha256); nothing was installed')

    # --- activate and roll back -------------------------------------------
    def _activate(self, version):
        folder = self.versions / version
        # The code-only updater cannot provision isolated installer runtimes.
        # Never activate code that would strand the current/.venv service path.
        if (self.current / '.venv').exists() and not (folder / '.venv').exists():
            raise UpdateError('this installation uses per-version runtimes; install the new release with install-pi.sh so its dependencies/browser are prepared before activation')
        self.data.mkdir(parents=True, exist_ok=True)
        inventory = self.data / 'cluster.json'
        legacy = self.current / 'cluster.json'
        if not inventory.exists() and not inventory.is_symlink() and legacy.is_file() and not legacy.is_symlink():
            shutil.copy2(legacy, inventory)
        for name in DATA_ITEMS:
            link = folder / name
            if link.exists() and not link.is_symlink():
                # The release ships a sample corpus; an inventory, if present, is owner data.
                if name in ('conversations.jsonl', 'cluster.json') and not (self.data / name).exists() and not (self.data / name).is_symlink():
                    if name == 'cluster.json':
                        shutil.copy2(link, self.data / name)
                    else:
                        shutil.copyfile(link, self.data / name)
                shutil.move(str(link), str(folder.parent / f'.{version}.{name}.bundled'))
            if link.is_symlink():
                link.unlink()
            os.symlink(os.path.relpath(self.data / name, folder), link)
        previous = self.installed_version()
        tmp = self.root / '.current.tmp'
        if tmp.is_symlink() or tmp.exists():
            tmp.unlink()
        os.symlink(os.path.join('versions', version), tmp)
        os.replace(tmp, self.current)
        state = self.state()
        self._save_state(dict(current=version, previous=previous if previous != version else state.get('previous')))

    def rollback(self):
        state = self.state()
        previous = state.get('previous')
        if not previous or not (self.versions / previous).exists():
            raise UpdateError('there is no previous version to roll back to')
        now = self.installed_version()
        self._activate(previous)
        self._log('rollback', to=previous, was=now)
        return dict(status='rolled-back', version=previous, from_version=now)


def _extract_safely(archive, destination):
    """Extract only regular files and folders, with no absolute paths, '..' or links."""
    destination.mkdir(parents=True)
    root = destination.resolve()
    with tarfile.open(archive, 'r:gz') as tar:
        for member in tar.getmembers():
            name = member.name
            if name.startswith('/') or '..' in Path(name).parts or '\\' in name:
                raise UpdateError(f'unsafe path in archive: {name!r}')
            if not (member.isfile() or member.isdir()):
                raise UpdateError(f'archive member {name!r} is not a plain file or folder')
            target = (destination / name).resolve()
            if root not in target.parents and target != root:
                raise UpdateError(f'archive member {name!r} lands outside the install')
        tar.extractall(destination, filter='data') if hasattr(tarfile, 'data_filter') else tar.extractall(destination)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Grove updates')
    parser.add_argument('command', choices=['status', 'check', 'install', 'rollback'])
    parser.add_argument('--root', default=None, help='install root (default: the folder above this file)')
    parser.add_argument('--manifest', default=None, help='manifest URL (default: settings.json "updates".manifest_url)')
    parser.add_argument('--approve', metavar='VERSION', default=None,
                        help='approve installing this exact version (required for every update)')
    args = parser.parse_args(argv)
    if args.root:
        root = Path(args.root)
    else:
        # Launched from versions/<v>/ (or through the current link): the install root is above versions/.
        here = Path(__file__).resolve().parent
        root = here.parent.parent if here.parent.name == 'versions' else here.parent
    manifest = args.manifest
    if manifest is None:
        settings = root / 'data' / 'settings.json'
        if settings.exists():
            manifest = json.loads(settings.read_text(encoding='utf8')).get('updates', {}).get('manifest_url', '')
    updater = Updater(root, manifest or '')
    try:
        if args.command == 'status':
            result = updater.status()
        elif args.command == 'check':
            result = updater.check()[0]
        elif args.command == 'install':
            result = updater.install(approved_version=args.approve)
        else:
            result = updater.rollback()
    except UpdateError as error:
        print(f'update: {error}', file=sys.stderr)
        return 1
    print(json.dumps(result, indent=1))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
