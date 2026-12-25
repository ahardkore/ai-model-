"""Owner-selected, bounded autonomy workflows. No model-selected commands or network."""
import ast
import json
from pathlib import Path
import posixpath
import re
from urllib.parse import unquote, urlsplit

from code_workspace import CodeWorkspace

POLICIES = {
    'coding': '',
    'documentation': 'Documentation workflow: edit only selected Markdown or text files; preserve meaning and existing links. Do not claim an external link was verified. No network or commands.',
    'dependency_audit': 'Dependency audit workflow: inspect only selected Python or requirements files; report static imports or declared packages, not vulnerabilities or installed versions. Do not install, download or run commands.',
    'research': 'Research workflow: use only owner-provided local references; cite their exact filenames and quotations. Mark unsupported claims explicitly. Do not search, fetch URLs or claim source verification.',
}


def policy(task):
    return POLICIES.get(task.get('task_type', 'coding'), '')


def _markdown(text):
    links = re.findall(r'!?\[[^\]]*\]\(([^)]+)\)', text)
    result = []
    for link in links:
        target = link.split(' ', 1)[0].strip('<>')
        try:
            parsed = urlsplit(target)
        except ValueError:
            continue
        if parsed.scheme or parsed.netloc or target.startswith('#'):
            continue
        result.append(unquote(parsed.path))
    return result


def _exists(workspace, path, directory=False):
    if directory:
        from code_workspace import _parts
        import os
        try:
            fd=workspace._directory(_parts(path))
            if fd is not None:
                os.close(fd)
                return True
        except (OSError,ValueError):
            return False
    try:
        return workspace.read(path) is not None
    except (OSError,ValueError):
        return False


def _quoted(text, reference):
    if not isinstance(reference,str):return False
    lines=[line.strip(' \t>#*') for line in reference.splitlines() if len(line.strip(' \t>#*'))>=5]
    candidates=re.findall(r'"([^"\n]{5,240})"|“([^”\n]{5,240})”|^\s*>\s*(.{5,240})$',text,re.M)
    for group in candidates:
        quote=next((value for value in group if value),'').strip()
        if quote and any(quote in line for line in lines):return True
    return False


def _imports(text):
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return []
    result = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            result.update(alias.name.split('.')[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            result.add(node.module.split('.')[0])
    return sorted(result)


def inspect(task, workspace):
    kind = task.get('task_type', 'coding')
    result = dict(workflow=kind, checks=[], issues=[])
    for name in task.get('targets', []):
        text = workspace.read(name)
        if text is None:
            continue
        if kind == 'documentation':
            if not name.lower().endswith(('.md', '.txt', '.rst')):
                result['issues'].append(name+': documentation targets must be Markdown or text.')
                continue
            for link in _markdown(text):
                if not link:
                    continue
                path = posixpath.normpath(posixpath.join(posixpath.dirname(name), link))
                if path.startswith('../') or path.startswith('/') or '\\' in path:
                    result['issues'].append(name+': local link escapes the selected scope: '+link)
                elif not _exists(workspace,path,link.endswith('/')):
                    result['issues'].append(name+': local link is not present in the scoped workspace: '+link)
            result['checks'].append(dict(path=name, local_links=len(_markdown(text))))
        elif kind == 'dependency_audit':
            if name.endswith('.py'):
                result['checks'].append(dict(path=name, imports=_imports(text)))
            elif Path(name).name.startswith('requirements') and name.endswith('.txt'):
                packages = [line.split('==')[0].split('>=')[0].split('<=')[0].split('~=')[0].split('[')[0].strip() for line in text.splitlines() if line.strip() and not line.lstrip().startswith('#')]
                result['checks'].append(dict(path=name, declared=packages[:100]))
            else:
                result['issues'].append(name+': dependency audit targets must be Python or requirements text.')
        elif kind == 'research':
            if not name.lower().endswith(('.md', '.txt', '.json')):
                result['issues'].append(name+': research targets must be Markdown, text or JSON.')
                continue
            if name.endswith('.json'):
                try:
                    json.loads(text)
                except ValueError:
                    result['issues'].append(name+': invalid JSON.')
            citations = [reference for reference in task.get('references', []) if reference in text]
            quoted = [reference for reference in citations if _quoted(text,workspace.read(reference))]
            result['checks'].append(dict(path=name, local_citations=citations, quoted_references=quoted))
            if task.get('references') and not citations:
                result['issues'].append(name+': no exact local reference filename was cited.')
            elif not quoted:
                result['issues'].append(name+': cite an exact quotation from an owner-provided local reference.')
    if kind == 'research' and not task.get('references'):
        result['issues'].append('Research requires owner-provided local references; internet is not enabled.')
    return result


def changes(before, after):
    if not isinstance(before,dict) or not isinstance(after,dict):return []
    result=[]
    previous={item.get('path'):item for item in before.get('checks',[]) if isinstance(item,dict)}
    for new in after.get('checks',[]):
        if not isinstance(new,dict):continue
        old=previous.get(new.get('path'))
        if not isinstance(old,dict):continue
        for key in ('imports','declared'):
            if key not in old or key not in new:continue
            added=sorted(set(new[key])-set(old[key]));removed=sorted(set(old[key])-set(new[key]))
            if added or removed:result.append(dict(path=old['path'],kind=key,added=added[:50],removed=removed[:50]))
    return result


def static_runner(task, workspace):
    data = inspect(task, workspace)
    return dict(status=1 if data['issues'] else 0, output='\n'.join(data['issues']) or 'Scoped static checks passed; behavior was not tested.',
                workflow=data['workflow'], checks=data['checks'][:8], issues=data['issues'][:12], static=True)


def static_only(plan):
    return bool(plan.get('tasks')) and all(task.get('test_mode', 'isolated' if task.get('task_type', 'coding') == 'coding' else 'static') == 'static'
               and not task.get('heldout') for task in plan['tasks'])
