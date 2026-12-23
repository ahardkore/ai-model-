"""Review-first, single-file changes in an administrator-selected project directory.

This is not an OS sandbox. The directory and its parents must be controlled by
trusted local users; do not allow another process to move directories during an
operation. Generated code is never executed here.
"""
import ast
import difflib
import json
import os
import secrets
import stat
import time
from pathlib import PurePosixPath, Path

MAX_FILE = 128 * 1024


def _parts(name):
    if not isinstance(name, str) or not name or len(name) > 512 or '\\' in name or any(ord(c) < 32 or ord(c) == 127 for c in name):
        raise ValueError('Enter a relative file path, such as my-app/index.html.')
    path = PurePosixPath(name)
    parts = name.split('/')
    if path.is_absolute() or len(parts) > 12 or any(not p or p.startswith('.') or len(p.encode()) > 200 for p in parts):
        raise ValueError('Use a relative path with no hidden, empty, or parent folders.')
    return parts


def check_syntax(name, text):
    """Parse supported formats without executing project code."""
    suffix = PurePosixPath(name).suffix.lower()
    if suffix not in ('.py', '.json'):
        return 'Not checked (only Python and JSON syntax are checked).'
    try:
        if suffix == '.py':
            compile(text, name, 'exec', dont_inherit=True)
        else:
            json.loads(text)
        return ('Python' if suffix == '.py' else 'JSON') + ' syntax OK; behavior was not tested.'
    except (SyntaxError, ValueError, RecursionError) as error:
        return 'Syntax issue: ' + str(error)[:500]


class CodeWorkspace:
    def __init__(self, root):
        if not root or not os.path.isabs(root) or os.path.realpath(root) == '/':
            raise ValueError('Set GROVE_PROJECT_ROOT to an existing absolute project directory on the Grove host.')
        self.root = Path(root)
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        self.root_fd = os.open(self.root, flags)
        self.pending = {}

    def close(self):
        os.close(self.root_fd)

    def _directory(self, parts, create=False):
        fd = os.dup(self.root_fd)
        try:
            for part in parts:
                try:
                    next_fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                except FileNotFoundError:
                    if not create:
                        os.close(fd)
                        return None
                    try:
                        os.mkdir(part, 0o700, dir_fd=fd)
                    except FileExistsError:
                        pass
                    next_fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                os.close(fd)
                fd = next_fd
            return fd
        except Exception:
            os.close(fd)
            raise

    def _read(self, directory, name):
        if directory is None:
            return None
        try:
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        except FileNotFoundError:
            return None
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError('Only regular files without additional hard links are supported.')
            if info.st_size > MAX_FILE:
                raise ValueError('File is too large to edit (128 KiB maximum).')
            with os.fdopen(fd, 'rb', closefd=False) as stream:
                data = stream.read(MAX_FILE + 1)
            if len(data) > MAX_FILE:
                raise ValueError('File is too large to edit (128 KiB maximum).')
            return data.decode('utf-8')
        except UnicodeDecodeError:
            raise ValueError('Only UTF-8 text files can be edited.') from None
        finally:
            os.close(fd)

    def read(self, name):
        parts = _parts(name)
        fd = self._directory(parts[:-1])
        try:
            return self._read(fd, parts[-1])
        finally:
            if fd is not None:
                os.close(fd)

    def inspect(self, name, include_strings=False, include_source=False):
        """Read metadata and bounded samples without following links or running code."""
        if type(include_strings) is not bool or type(include_source) is not bool:
            raise ValueError('Inspection options must be true or false.')
        parts = _parts(name)
        directory = self._directory(parts[:-1])
        if directory is None:
            raise ValueError('File not found.')
        try:
            try:
                fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
            except FileNotFoundError:
                raise ValueError('File not found.') from None
        finally:
            os.close(directory)
        try:
            before = os.fstat(fd)
            if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
                raise ValueError('Only regular files without additional hard links are supported.')
            from code_inspection import inspect
            with os.fdopen(fd, 'rb', closefd=False) as stream:
                report = inspect(stream, name, include_strings, include_source)
            after = os.fstat(fd)
            if (before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (after.st_size, after.st_mtime_ns, after.st_ctime_ns):
                raise ValueError('File changed during inspection. Try again.')
            return report
        finally:
            os.close(fd)

    def list_files(self, limit=200):
        """List visible regular files without following links, bounded for large trees."""
        found, directories, scanned = [], 0, 0
        errors = []
        pending = [(os.dup(self.root_fd), '')]
        try:
            while pending and len(found) < limit and directories < 200 and scanned <= 4000:
                fd, prefix = pending.pop()
                try:
                    directories += 1
                    with os.scandir(fd) as entries:
                        for entry in entries:
                            scanned += 1
                            if scanned > 4000:
                                break
                            if entry.name.startswith('.') or entry.name in ('node_modules', '__pycache__', 'venv', 'build', 'dist'):
                                continue
                            name = prefix + entry.name
                            try:
                                _parts(name)
                                info = entry.stat(follow_symlinks=False)
                                if stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                                    found.append(name)
                                    if len(found) >= limit:
                                        break
                                elif stat.S_ISDIR(info.st_mode) and len(pending) < 200:
                                    child = os.open(entry.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                                    pending.append((child, name + '/'))
                            except OSError:
                                errors.append(name)
                            except ValueError:
                                continue
                finally:
                    os.close(fd)
            return {'files': sorted(found), 'errors': errors, 'limited': bool(errors) or bool(pending) or len(found) >= limit or directories >= 200 or scanned > 4000}
        finally:
            for fd, _ in pending:
                os.close(fd)

    def propose_batch(self, session, changes):
        if not isinstance(changes, list) or not 1 <= len(changes) <= 8:
            raise ValueError('Choose one to eight files.')
        names = [change[0] for change in changes]
        if len(set(names)) != len(names):
            raise ValueError('Each target file must be unique.')
        # Validate all drafts before creating any proposals.
        for name, before, after in changes:
            _parts(name)
            if not isinstance(after, str) or len(after.encode('utf-8')) > MAX_FILE:
                raise ValueError('Each proposed file must be UTF-8 text under 128 KiB.')
        changes = [c for c in changes if c[1] != c[2]]
        if not changes:
            raise ValueError('The proposed files are unchanged.')
        created = []
        try:
            for name, before, after in changes:
                created.append(self.propose(session, name, before, after))
            return created
        except Exception:
            for item in created:
                self.pending.pop(item['proposal'], None)
            raise

    def propose(self, session, name, before, after):
        _parts(name)
        if not isinstance(after, str) or len(after.encode('utf-8')) > MAX_FILE:
            raise ValueError('Proposed file exceeds the 128 KiB limit.')
        if before == after:
            raise ValueError('The proposed file is unchanged.')
        now = time.monotonic()
        self.pending = {k: v for k, v in self.pending.items() if now - v[0] < 900}
        if len(self.pending) >= 32:
            raise ValueError('Too many pending changes; apply or discard one first.')
        token = secrets.token_urlsafe(24)
        item = (now, session, name, before, after)
        view = self._proposal_view(token, item)
        self.pending[token] = item
        return view

    def _proposal_view(self, token, item):
        _, _, name, before, after = item
        diff = ''.join(difflib.unified_diff((before or '').splitlines(keepends=True), after.splitlines(keepends=True),
                                            fromfile=name if before is not None else '/dev/null', tofile=name))
        return {'proposal': token, 'path': name, 'diff': diff or '(File content differs; review the full text.)', 'content': after, 'new': before is None, 'check': check_syntax(name, after)}

    def recover_proposals(self, session, tokens):
        """Restore known capabilities only; never enumerate proposals by session."""
        if not isinstance(tokens, list) or not 1 <= len(tokens) <= 8 or not all(isinstance(t, str) and len(t) <= 128 for t in tokens) or len(set(tokens)) != len(tokens):
            raise ValueError('Invalid saved draft references.')
        proposals, unavailable = [], 0
        for token in tokens:
            try:
                item = self.get_proposal(session, token)
            except ValueError:
                unavailable += 1
                continue
            view = self._proposal_view(token, item)
            try:
                view['stale'] = self.read(item[2]) != item[3]
            except (OSError, ValueError):
                view['stale'] = True
            proposals.append(view)
        return {'proposals': proposals, 'unavailable': unavailable}

    def get_proposal(self, session, token):
        if not isinstance(token, str):
            raise ValueError('Proposal not found or expired. Create a new proposal.')
        item = self.pending.get(token)
        if not item or item[1] != session or time.monotonic() - item[0] >= 900:
            raise ValueError('Proposal not found or expired. Create a new proposal.')
        return item

    def draft_changes(self, session, tokens):
        """Return validated, unsaved drafts for a test snapshot, without publishing."""
        if not isinstance(tokens, list) or not 1 <= len(tokens) <= 8 or not all(isinstance(t, str) for t in tokens) or len(set(tokens)) != len(tokens):
            raise ValueError('Choose one to eight distinct draft proposals.')
        changes = {}
        for token in tokens:
            _, _, name, before, after = self.get_proposal(session, token)
            if name in changes:
                raise ValueError('Cannot test multiple drafts for the same file.')
            if self.read(name) != before:
                raise ValueError(f'{name} changed since review. Create a new draft before testing.')
            changes[name] = (before, after)
        return changes

    def revise(self, session, token, content):
        """Replace a proposal without publishing; old approval tokens become invalid."""
        item = self.get_proposal(session, token)
        _, _, name, before, old_content = item
        if not isinstance(content, str) or len(content.encode('utf-8')) > MAX_FILE:
            raise ValueError('Proposed file exceeds the 128 KiB limit.')
        if content == old_content:
            raise ValueError('The proposed draft did not change.')
        if self.read(name) != before:
            raise ValueError('The file changed since review. Make a new proposal before applying.')
        # Free the old slot while reserving a fresh token. Restore the old
        # proposal if validation fails, so users never lose a review by mistake.
        del self.pending[token]
        try:
            return self.propose(session, name, before, content)
        except Exception:
            self.pending[token] = item
            raise

    def discard(self, session, token):
        self.get_proposal(session, token)
        del self.pending[token]

    def apply(self, session, token):
        item = self.get_proposal(session, token)
        _, _, name, before, after = item
        parts = _parts(name)
        directory = self._directory(parts[:-1], create=True)
        temp = None
        try:
            if self._read(directory, parts[-1]) != before:
                raise ValueError('The file changed since review. Make a new proposal before applying.')
            mode = 0o600 if before is None else stat.S_IMODE(os.stat(parts[-1], dir_fd=directory, follow_symlinks=False).st_mode) & 0o777
            # Use an exclusive temporary file in the same directory for atomic replacement.
            for _ in range(10):
                temp = '.grove-' + secrets.token_hex(16)
                try:
                    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory)
                    break
                except FileExistsError:
                    continue
            else:
                temp = None
                raise ValueError('Could not allocate a temporary file.')
            with os.fdopen(fd, 'wb') as stream:
                os.fchmod(stream.fileno(), mode)
                stream.write(after.encode('utf-8'))
                stream.flush()
                os.fsync(stream.fileno())
            # Recheck immediately before publication. Local concurrent writers
            # still require coordination; this is not a cross-process lock.
            if self._read(directory, parts[-1]) != before:
                raise ValueError('The file changed since review. Make a new proposal before applying.')
            os.replace(temp, parts[-1], src_dir_fd=directory, dst_dir_fd=directory)
            temp = None
            os.fsync(directory)
            del self.pending[token]
            return name
        finally:
            if temp:
                try:
                    os.unlink(temp, dir_fd=directory)
                except FileNotFoundError:
                    pass
            os.close(directory)
