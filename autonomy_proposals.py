"""Prepare or explicitly publish evidence-backed development candidates as draft PRs.

No Git operation touches the live checkout. Publication requires an explicit
repository and base; it never merges, deploys or overrides an existing branch.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile

import file_locks as fcntl
from autonomy_store import Store, digest
from cluster_setup import private_json, private_text
from code_workspace import CodeWorkspace, MAX_FILE, _parts
from daily_improvement import diff_lines, review_diff


ID = re.compile(r'\d{4}-\d{2}-\d{2}-[a-f0-9]{12}\Z')
REPOSITORY = re.compile(r'[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}\Z')
SHA = re.compile(r'[a-f0-9]{40,64}\Z')
PUBLIC_FIELDS = ('state', 'experiment', 'branch', 'base', 'base_commit', 'repository', 'url', 'number', 'commit', 'draft',
                 'fingerprint', 'prepared_at', 'published_at', 'error')


@dataclass
class Candidate:
    identifier: str
    folder: Path
    report: dict
    manifest: dict
    originals: dict
    files: dict
    patch: str
    fingerprint: str


def experiment_id(value):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise ValueError('Use an exact experiment ID (YYYY-MM-DD followed by 12 hexadecimal characters).')
    return value


def repository_slug(value):
    if isinstance(value, str) and value.casefold().endswith('.git'):
        value=value[:-4]
    if not isinstance(value, str) or not REPOSITORY.fullmatch(value) or any(part in ('.', '..') for part in value.split('/')):
        raise ValueError('Use an explicit GitHub repository in OWNER/REPO form.')
    return value


def base_branch(value):
    if (not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._/-]{0,149}', value)
            or any(not part or part.startswith('.') or part.endswith(('.lock', '.')) for part in value.split('/'))
            or '..' in value or '@{' in value):
        raise ValueError('Use a safe Git base branch name, such as main or release/1.0.')
    return value


def policy(value):
    if value is None:
        return dict(enabled=False)
    if not isinstance(value, dict) or set(value) - {'enabled', 'repository', 'base'}:
        raise ValueError('proposal_pr supports only enabled, repository and base.')
    if type(value.get('enabled', False)) is not bool:
        raise ValueError('proposal_pr.enabled must be boolean.')
    result = dict(enabled=value.get('enabled', False))
    if 'repository' in value:
        result['repository'] = repository_slug(value['repository'])
    if 'base' in value:
        result['base'] = base_branch(value['base'])
    if result['enabled'] and 'repository' not in result:
        raise ValueError('Automatic draft PRs require an explicit proposal_pr.repository.')
    if result['enabled']:
        result.setdefault('base', 'main')
    return result


def _regular(path, maximum):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError('Required candidate evidence is missing or not a regular file.')
    info = path.stat(follow_symlinks=False)
    if not stat.S_ISREG(info.st_mode) or (hasattr(info, 'st_nlink') and info.st_nlink != 1) or info.st_size > maximum:
        raise ValueError('Candidate evidence is oversized or has additional links.')
    return path.read_bytes()


def _json(path, maximum=1024*1024):
    try:
        value = json.loads(_regular(path, maximum))
    except (UnicodeDecodeError, ValueError) as error:
        raise ValueError('Candidate evidence is invalid: '+path.name) from error
    if not isinstance(value, dict):
        raise ValueError('Candidate evidence must be an object: '+path.name)
    return value


def _folder(root, identifier):
    root = Path(root).resolve()
    folder = root/experiment_id(identifier)
    if folder.is_symlink() or not folder.is_dir() or folder.resolve().parent != root:
        raise ValueError('Experiment folder not found or unsafe.')
    return folder


@contextmanager
def _lock(root, identifier):
    root = Path(root).resolve()
    _folder(root, identifier)
    path = root/('proposal-'+identifier+'.lock')
    if path.is_symlink():
        raise ValueError('Proposal lock is not a regular file.')
    fd = os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    with os.fdopen(fd, 'a') as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('Another proposal operation is active for this experiment.') from None
        yield


def _names(value, label):
    if (not isinstance(value, list) or not 1 <= len(value) <= 8
            or any(not isinstance(name, str) for name in value) or len(set(value)) != len(value)):
        raise ValueError(label+' must contain 1–8 unique file paths.')
    for name in value:
        _parts(name)
    return value


def candidate(source, root, identifier, *, require_evidence=False):
    from autonomy_skills import ordinary_failure, test_signal
    folder = _folder(root, identifier)
    report = _json(folder/'report.json')
    if report.get('state') != 'awaiting_review' or test_signal(report.get('candidate'))['kind'] != 'passed':
        raise ValueError('Only a passing candidate awaiting review can be proposed.')
    if report.get('source_changed_during_run'):
        raise ValueError('Source changed during the experiment; rerun before proposing it.')
    reproduction = report.get('reproduction')
    review = report.get('review')
    if require_evidence and (not isinstance(reproduction, dict) or not isinstance(review, dict)):
        raise ValueError('Automatic publication requires a recorded reproduction and independent review.')
    if require_evidence and (report.get('test_files_changed') or
                             (isinstance(report.get('changed'), list) and
                              any(isinstance(name, str) and Path(name).name.startswith('test') for name in report['changed']))):
        raise ValueError('Automatic publication cannot change test files; review them manually.')
    if reproduction is not None:
        if (not isinstance(reproduction, dict) or not ordinary_failure(reproduction.get('baseline'))
                or test_signal(reproduction.get('candidate'))['kind'] != 'passed'):
            raise ValueError('The reproduction must fail on the baseline and pass on the candidate.')
    if review is not None:
        if (not isinstance(review, dict) or review.get('verdict') != 'approve'
                or review.get('requires_owner_permission') is not False):
            raise ValueError('Advisory review is not approved or requests owner permission.')
    if report.get('evidence_workflow') is True and (reproduction is None or review is None):
        raise ValueError('Evidence workflow is incomplete; rerun before proposing it.')
    manifest = _json(folder/'release-candidate.json')
    originals = _json(folder/'originals.json', 2*1024*1024)
    if manifest.get('schema') != 1 or manifest.get('deployment') != 'requires human approval':
        raise ValueError('Candidate is not a supported manual-review release package.')
    if any(not isinstance(name, str) or (value is not None and not isinstance(value, str)) for name, value in originals.items()):
        raise ValueError('Invalid saved originals.')
    if manifest.get('source_digest') != digest(originals):
        raise ValueError('Saved originals do not match the candidate manifest.')
    changed = _names(report.get('changed'), 'Candidate changes')
    if manifest.get('changed') != changed or any(name not in originals for name in changed):
        raise ValueError('Changed paths do not match the release evidence.')
    for name in originals:
        _parts(name)
    targets = manifest.get('targets')
    if targets is not None:
        targets = _names(targets, 'Candidate targets')
        if not set(changed).issubset(targets) or any(name not in originals for name in targets):
            raise ValueError('Candidate targets do not match the changed paths and originals.')
    workspace = folder/'workspace'
    if workspace.is_symlink() or not workspace.is_dir():
        raise ValueError('Candidate workspace is missing or unsafe.')
    files = {}
    reader = CodeWorkspace(str(workspace))
    try:
        for name in changed:
            value = reader.read(name)
            if not isinstance(value, str) or len(value.encode('utf8')) > MAX_FILE or value == originals[name]:
                raise ValueError('A changed file is missing, oversized or unchanged in the candidate.')
            files[name] = value
        if targets is not None:
            all_targets = {name: reader.read(name) for name in targets}
            if any(value is not None and not isinstance(value, str) for value in all_targets.values()):
                raise ValueError('Invalid candidate target text.')
            if manifest.get('candidate_digest') != digest(all_targets):
                raise ValueError('Candidate files do not match the release manifest.')
    finally:
        reader.close()
    if (isinstance(report.get('approach_digest'), str) and isinstance(manifest.get('candidate_digest'), str)
            and report['approach_digest'] != manifest['candidate_digest']):
        raise ValueError('Candidate and report digests disagree.')
    patch = ''.join(review_diff(name, originals[name], files[name]) for name in changed)
    try:
        saved = _regular(folder/'changes.diff', 2*1024*1024).decode('utf8')
    except UnicodeDecodeError as error:
        raise ValueError('Saved candidate diff is not UTF-8.') from error
    if saved != patch:
        raise ValueError('Saved candidate diff does not match the originals and candidate files.')
    source = Path(source).resolve()
    live = CodeWorkspace(str(source))
    try:
        for name in changed:
            if live.read(name) != originals[name]:
                raise ValueError('Live source differs from the candidate baseline: '+name+'. Rerun the experiment.')
    finally:
        live.close()
    return Candidate(identifier, folder, report, manifest, originals, files, patch,
                     digest(dict(originals={name:originals[name] for name in changed}, candidate=files,
                                 source=manifest.get('source_digest'), candidate_manifest=manifest.get('candidate_digest'))))


def _quote(name):
    if re.fullmatch(r'[A-Za-z0-9_./-]+', name):
        return name
    escaped = []
    for byte in name.encode('utf8'):
        if byte in (34, 92):
            escaped.append('\\'+chr(byte))
        elif 32 <= byte < 127:
            escaped.append(chr(byte))
        else:
            escaped.append('\\%03o' % byte)
    return '"'+''.join(escaped)+'"'


def git_patch(item):
    import difflib
    chunks = []
    for name, after in item.files.items():
        before = item.originals[name]
        chunks.append('diff --git '+_quote('a/'+name)+' '+_quote('b/'+name)+'\n')
        if before is None:
            chunks.append('new file mode 100644\n')
            if not after:
                chunks.append('index 0000000..e69de29\n')
        lines = difflib.unified_diff(diff_lines(before), diff_lines(after),
                                     fromfile='/dev/null' if before is None else _quote('a/'+name),
                                     tofile=_quote('b/'+name))
        chunks.extend(line if line.endswith('\n') else line+'\n\\ No newline at end of file\n' for line in lines)
    return ''.join(chunks)


def _receipt(store, item):
    existing = store.get('proposal', item.identifier)
    if existing and existing.get('fingerprint') != item.fingerprint:
        raise ValueError('This experiment already has a different proposal fingerprint; inspect it before retrying.')
    return existing or dict(state='prepared', experiment=item.identifier, fingerprint=item.fingerprint,
                             prepared_at=datetime.now(timezone.utc).isoformat())


def _save(store, item, record):
    store.put('proposal', item.identifier, record)
    private_json(item.folder/'proposal.json', record)


def prepare_candidate(source, root, identifier):
    root = Path(root).resolve()
    with _lock(root, identifier):
        item = candidate(source, root, identifier)
        store = Store(root)
        record = _receipt(store, item)
        private_text(item.folder/'proposal.patch', git_patch(item))
        _save(store, item, record)
        return dict(record, patch=str(item.folder/'proposal.patch'), changed=list(item.files))


def _origin(value):
    if not isinstance(value, str):
        return None
    value = value.strip()
    match = re.fullmatch(r'(?:https://github\.com/|ssh://git@github\.com/|git@github\.com:)([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?', value, re.I)
    if not match:
        return None
    try:
        return repository_slug(match.group(1))
    except ValueError:
        return None


def _pr_url(value, slug):
    if not isinstance(value, str):
        return None
    match = re.fullmatch(r'https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/pull/([1-9][0-9]*)/?', value)
    if not match or match.group(1).casefold() != slug.casefold():
        return None
    return dict(url=value.rstrip('/'), number=int(match.group(2)))


class Commands:
    def __init__(self):
        pass

    def run(self, args, cwd=None, data=None, local=False, check=True, env_extra=None):
        env = dict(os.environ, GIT_TERMINAL_PROMPT='0', GIT_LITERAL_PATHSPECS='1', GIT_NO_REPLACE_OBJECTS='1', GIT_OPTIONAL_LOCKS='0')
        if local:
            env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull, GIT_ATTR_NOSYSTEM='1')
        if env_extra:
            env.update(env_extra)
        try:
            result = subprocess.run(args, cwd=cwd, input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    timeout=90, env=env, check=False)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise ValueError(args[0]+' could not complete; check installation and connectivity.') from error
        if check and result.returncode:
            # Never persist raw Git/GitHub output; URLs or remote errors can contain credentials.
            command = next((arg for arg in args[1:] if arg in ('clone','fetch','checkout','ls-tree','cat-file','add','diff','commit','rev-parse','ls-remote','push','remote','list','create')), 'command')
            raise ValueError(args[0]+' '+command+' failed (exit '+str(result.returncode)+'); inspect Git/GitHub locally.')
        return result


def _git(commands, cwd, *args, data=None, local=True, check=True, env_extra=None):
    return commands.run(['git', '-c', 'core.hooksPath='+str(Path(cwd).parent/'.grove-empty-hooks'), *args],
                        cwd=cwd, data=data, local=local, check=check, env_extra=env_extra)


def _text(value):
    return value.decode('utf8') if isinstance(value, bytes) else value


def _git_base(commands, checkout, commit, name):
    result = _git(commands, checkout, 'ls-tree', '-z', commit, '--', name)
    if not result.stdout:
        return None
    entry = result.stdout.rstrip(b'\0').split(b'\t', 1)
    if len(entry) != 2 or entry[0].split(b' ', 1)[0] not in (b'100644', b'100755'):
        raise ValueError('A candidate path is not a regular tracked file at the base: '+name)
    blob = _git(commands, checkout, 'cat-file', 'blob', commit+':'+name).stdout
    try:
        return blob.decode('utf8')
    except UnicodeDecodeError as error:
        raise ValueError('A base file is not UTF-8: '+name) from error


def _body(item, base, slug):
    from autonomy_skills import ordinary_failure, test_signal
    report = item.report
    selected = test_signal(report.get('candidate'))['kind'] == 'passed'
    reproduction = report.get('reproduction') or {}
    review = report.get('review') or {}
    lines = ['## Grove development proposal', '', 'This is a draft for owner review. Grove does not merge or deploy it.', '',
             '- Experiment: `'+item.identifier+'`', '- Base: `'+base+'`', '- Repository: `'+slug+'`',
             '- Candidate fingerprint: `'+item.fingerprint+'`', '- Selected tests: '+('passed' if selected else 'not verified'),
             '- Reproduction: '+('baseline failed; candidate passed' if ordinary_failure(reproduction.get('baseline')) and test_signal(reproduction.get('candidate'))['kind']=='passed' else 'not recorded'),
             '- Independent model review: '+('advisory approval' if review.get('verdict') == 'approve' else 'not recorded'),
             '', 'The complete repository CI runs independently on this pull request. Review the diff and CI before merging.',
             'No private prompts, model reasoning or local paths are included in this description.']
    return '\n'.join(lines)+'\n'


def _listed(commands, checkout, slug, base, branch):
    result = commands.run(['gh', 'pr', 'list', '--repo', slug, '--head', branch, '--base', base,
                           '--state', 'open', '--json', 'number,url,isDraft,headRepository'], cwd=checkout)
    try:
        rows = json.loads(result.stdout)
    except (UnicodeDecodeError, ValueError) as error:
        raise ValueError('GitHub returned invalid pull request data.') from error
    if not isinstance(rows, list):
        raise ValueError('GitHub returned invalid pull request data.')
    matches = []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError('GitHub returned an invalid pull request.')
        if 'headRepository' in row:
            head = row['headRepository']
            if head is None:
                continue
            if not isinstance(head, dict):
                raise ValueError('GitHub returned an invalid pull request head repository.')
            name = head.get('nameWithOwner')
            owner = head.get('owner')
            if not isinstance(name, str) and isinstance(owner, dict) and isinstance(owner.get('login'), str) and isinstance(head.get('name'), str):
                name = owner['login']+'/'+head['name']
            if not isinstance(name, str):
                raise ValueError('GitHub returned an invalid pull request head repository.')
            if name.casefold() != slug.casefold():
                continue
        matches.append(row)
    if len(matches) > 1:
        raise ValueError('GitHub returned ambiguous pull requests for this branch.')
    if not matches:
        return None
    row = matches[0]
    if type(row.get('number')) is not int or row['number'] < 1:
        raise ValueError('GitHub returned an invalid pull request.')
    value = _pr_url(row.get('url'), slug)
    if not value or value['number'] != row['number']:
        raise ValueError('GitHub returned an unexpected pull request URL.')
    if type(row.get('isDraft')) is bool:
        value['draft'] = row['isDraft']
    return value


def _checkpoint(root):
    from autonomy_control import checkpoint
    checkpoint(root)


def publish_candidate(source, root, identifier, *, base, repository, require_evidence=False, commands=None):
    base = base_branch(base)
    repository = repository_slug(repository)
    root, source = Path(root).resolve(), Path(source).resolve()
    commands = commands or Commands()
    with _lock(root, identifier):
        item = candidate(source, root, identifier, require_evidence=require_evidence)
        store = Store(root)
        record = _receipt(store, item)
        if record.get('state') == 'published':
            if record.get('base') == base and record.get('repository') == repository and _pr_url(record.get('url'), repository):
                return record
            raise ValueError('This candidate was already published to a different base or repository.')
        if record.get('base') not in (None, base) or record.get('repository') not in (None, repository):
            raise ValueError('This candidate already has a different publication destination.')
        branch = 'grove/improvement-'+identifier
        record.update(state='publishing', branch=branch, base=base, repository=repository)
        record.pop('error', None)
        private_text(item.folder/'proposal.patch', git_patch(item))
        _save(store, item, record)
        try:
            _checkpoint(root)
            if not shutil.which('git') or not shutil.which('gh'):
                raise ValueError('Publishing needs Git and authenticated GitHub CLI (gh); no push was attempted.')
            top = commands.run(['git', 'rev-parse', '--show-toplevel'], cwd=source, local=True)
            if Path(_text(top.stdout).strip()).resolve() != source:
                raise ValueError('Source must be the root of the Git checkout; the live checkout is never modified.')
            origin = commands.run(['git', 'remote', 'get-url', 'origin'], cwd=source, local=True)
            origin_url = _text(origin.stdout).strip()
            if _origin(origin_url) is None or _origin(origin_url).casefold() != repository.casefold():
                raise ValueError('origin must point to the explicitly named GitHub repository; embedded URL credentials are not accepted.')
            with tempfile.TemporaryDirectory(prefix='grove-proposal-') as temporary:
                parent = Path(temporary)
                checkout = parent/'checkout'
                (parent/'.grove-empty-hooks').mkdir(mode=0o700)
                commands.run(['git', 'clone', '--quiet', '--shared', '--no-checkout', str(source), str(checkout)],
                             cwd=parent, local=True)
                _git(commands, checkout, 'remote', 'set-url', 'origin', origin_url)
                _git(commands, checkout, 'fetch', '--quiet', '--no-tags', 'origin', 'refs/heads/'+base, local=False)
                commit = _text(_git(commands, checkout, 'rev-parse', 'FETCH_HEAD').stdout).strip()
                if not SHA.fullmatch(commit):
                    raise ValueError('Git did not return a valid base commit.')
                _git(commands, checkout, 'checkout', '--quiet', '--detach', commit)
                for name, text in item.files.items():
                    if _git_base(commands, checkout, commit, name) != item.originals[name]:
                        raise ValueError('Git base differs from the candidate originals: '+name+'. Rerun against that base.')
                    path = checkout/name
                    for part in list(path.parents):
                        if part == checkout:
                            break
                        if part.is_symlink():
                            raise ValueError('A candidate parent is a symlink in the base.')
                    if path.is_symlink() or not path.resolve().is_relative_to(checkout.resolve()):
                        raise ValueError('A candidate path escapes the isolated checkout.')
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(text.encode('utf8'))
                _git(commands, checkout, 'add', '--', *item.files)
                _git(commands, checkout, 'diff', '--cached', '--check')
                stamp = item.report.get('started')
                try:
                    parsed = datetime.fromisoformat(stamp.replace('Z', '+00:00'))
                    if parsed.tzinfo is None:
                        raise ValueError('No timezone')
                    date = parsed.astimezone(timezone.utc).isoformat()
                except (AttributeError, ValueError):
                    raise ValueError('Candidate start time is invalid; no commit was made.') from None
                title = 'Grove: improvement candidate '+identifier
                _git(commands, checkout, '-c', 'user.name=Grove', '-c', 'user.email=grove@localhost',
                     '-c', 'commit.gpgsign=false', '-c', 'core.autocrlf=false', 'commit', '--quiet', '-m', title,
                     local=True, env_extra={'GIT_AUTHOR_DATE':date,'GIT_COMMITTER_DATE':date})
                head = _text(_git(commands, checkout, 'rev-parse', 'HEAD').stdout).strip()
                if not SHA.fullmatch(head):
                    raise ValueError('Git did not return a valid candidate commit.')
                record.update(commit=head, base_commit=commit)
                _save(store, item, record)
                _checkpoint(root)
                refs = _git(commands, checkout, 'ls-remote', '--heads', 'origin', 'refs/heads/'+branch, local=False)
                remote = _text(refs.stdout).split()
                if remote:
                    if len(remote) != 2 or remote[0] != head or remote[1] != 'refs/heads/'+branch:
                        raise ValueError('Remote candidate branch exists with different content; refusing to overwrite it.')
                else:
                    _git(commands, checkout, 'push', '--quiet', 'origin', 'HEAD:refs/heads/'+branch, local=False)
                _checkpoint(root)
                existing = _listed(commands, checkout, repository, base, branch)
                if existing is None:
                    body = parent/'pr.md'
                    private_text(body, _body(item, base, repository))
                    created = commands.run(['gh', 'pr', 'create', '--repo', repository, '--base', base, '--head', branch,
                                            '--draft', '--title', title, '--body-file', str(body)], cwd=checkout, check=False)
                    if created.returncode:
                        existing = _listed(commands, checkout, repository, base, branch)
                        if existing is None:
                            raise ValueError('GitHub could not create the draft PR; retry safely to reconcile it.')
                    else:
                        existing = _pr_url(_text(created.stdout).strip(), repository)
                        if existing is not None:
                            existing['draft'] = True
                        else:
                            existing = _listed(commands, checkout, repository, base, branch)
                        if existing is None:
                            raise ValueError('GitHub did not return a verified PR URL; retry safely to reconcile it.')
                record.update(state='published', published_at=datetime.now(timezone.utc).isoformat(), **existing)
                record.pop('error', None)
                _save(store, item, record)
                return record
        except ValueError as error:
            record.update(state='publication_failed', error=str(error))
            _save(store, item, record)
            raise


def public(record):
    if not isinstance(record, dict):
        return None
    result = {key:record[key] for key in PUBLIC_FIELDS if key in record}
    if isinstance(result.get('error'), str):
        result['error'] = result['error'][:500]
    return result
