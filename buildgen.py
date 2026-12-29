"""Build-file generation from a project spec (foundation audit #42).

``generate`` renders a deterministic ``pyproject.toml`` (setuptools
backend, project metadata, dependencies, optional groups, console
scripts) or a ``Makefile`` (named targets with prerequisites and
recipes) from a bounded spec dict. This covers the common Python
project shapes Grove scaffolds; it is not a Make/Ninja/Bazel engine —
no variable system, pattern rules, or incremental-build semantics.
Strings are validated (no embedded quotes/newlines) so generated files
stay well-formed.
"""
import hashlib
import os
from pathlib import Path
import re

MAX_ITEMS = 100
MAX_TEXT_CHARS = 200
_NAME = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]*$')
_TARGET = re.compile(r'^[A-Za-z0-9_.-]+$')
_ENTRY = re.compile(r'^[A-Za-z_][A-Za-z0-9_.]*:[A-Za-z_][A-Za-z0-9_]*$')


def _text(value, label):
    if not isinstance(value, str) or len(value) > MAX_TEXT_CHARS \
            or '"' in value or '\\' in value \
            or any((ord(char) < 0x20 and char != '\t') or ord(char) == 0x7f for char in value):
        raise ValueError('%s must be short text without quotes, backslashes, or newlines.' % label)
    return value


def _string_list(value, label):
    if value is None:
        return []
    if not isinstance(value, (list, tuple)) or len(value) > MAX_ITEMS:
        raise ValueError('%s must be a list of at most %d items.' % (label, MAX_ITEMS))
    return [_text(item, label) for item in value]


def _toml_list(items):
    return '[' + ', '.join('"%s"' % item for item in items) + ']'


def pyproject(spec):
    """Render a pyproject.toml from {name, version, description, ...}."""
    if not isinstance(spec, dict):
        raise ValueError('Project spec must be an object.')
    name = spec.get('name')
    if not isinstance(name, str) or len(name) > 100 or not _NAME.fullmatch(name):
        raise ValueError('Project name must be a valid distribution name.')
    version = _text(spec.get('version', '0.1.0'), 'version') or '0.1.0'
    description = _text(spec.get('description', ''), 'description')
    requires_python = _text(spec.get('requires_python', ''), 'requires_python')
    dependencies = _string_list(spec.get('dependencies'), 'dependencies')
    lines = ['[build-system]',
             'requires = ["setuptools>=61"]',
             'build-backend = "setuptools.build_meta"',
             '',
             '[project]',
             'name = "%s"' % name,
             'version = "%s"' % version]
    if description:
        lines.append('description = "%s"' % description)
    if requires_python:
        lines.append('requires-python = "%s"' % requires_python)
    lines.append('dependencies = %s' % _toml_list(dependencies))
    groups = spec.get('optional_dependencies') or {}
    if not isinstance(groups, dict) or len(groups) > 20:
        raise ValueError('optional_dependencies must be an object of at most 20 groups.')
    if groups:
        lines += ['', '[project.optional-dependencies]']
        for group in sorted(groups):
            if not _NAME.fullmatch(str(group)):
                raise ValueError('Optional-dependency group names must be valid.')
            lines.append('%s = %s' % (group, _toml_list(_string_list(groups[group], 'optional_dependencies'))))
    scripts = spec.get('scripts') or {}
    if not isinstance(scripts, dict) or len(scripts) > MAX_ITEMS:
        raise ValueError('scripts must be an object.')
    if scripts:
        lines += ['', '[project.scripts]']
        for command in sorted(scripts):
            if not _NAME.fullmatch(str(command)):
                raise ValueError('Script names must be valid.')
            target = scripts[command]
            if not isinstance(target, str) or not _ENTRY.fullmatch(target):
                raise ValueError('Script targets must look like "package.module:function".')
            lines.append('%s = "%s"' % (command, target))
    return '\n'.join(lines) + '\n'


def makefile(spec):
    """Render a Makefile from {targets: [{name, deps, recipe}, ...]}."""
    if not isinstance(spec, dict) or not isinstance(spec.get('targets'), (list, tuple)):
        raise ValueError('Makefile spec must be an object with a targets list.')
    targets = spec['targets']
    if not 1 <= len(targets) <= MAX_ITEMS:
        raise ValueError('Makefile needs 1 to %d targets.' % MAX_ITEMS)
    rendered = []
    names = []
    for target in targets:
        if not isinstance(target, dict):
            raise ValueError('Each Makefile target must be an object.')
        name = target.get('name')
        if not isinstance(name, str) or not _TARGET.fullmatch(name):
            raise ValueError('Target names must be valid make targets.')
        deps = _string_list(target.get('deps'), 'deps')
        for dep in deps:
            if not _TARGET.fullmatch(dep):
                raise ValueError('Target prerequisites must be valid target/file names.')
        recipe = target.get('recipe') or []
        if not isinstance(recipe, (list, tuple)) or len(recipe) > MAX_ITEMS:
            raise ValueError('Each recipe must list at most %d commands.' % MAX_ITEMS)
        for command in recipe:
            if not isinstance(command, str) or '\n' in command or '\r' in command or len(command) > MAX_TEXT_CHARS:
                raise ValueError('Recipe commands must be short single lines.')
        if name in names:
            raise ValueError('Duplicate Makefile target name: %s' % name)
        names.append(name)
        rendered.append('%s:%s' % (name, ''.join(' ' + dep for dep in deps)))
        rendered.extend('\t' + command for command in recipe)
        rendered.append('')
    header = '.PHONY: %s\n\n' % ' '.join(names)
    return header + '\n'.join(rendered).rstrip('\n') + '\n'


def generate(spec, kind):
    """Generate build-file text for kind 'pyproject' or 'makefile'."""
    if kind == 'pyproject':
        return pyproject(spec)
    if kind == 'makefile':
        return makefile(spec)
    raise ValueError("Build kind must be 'pyproject' or 'makefile'.")


def _write_private(target,data):
    fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as stream:
        stream.write(data)
    try:os.chmod(target,0o600)
    except OSError:pass


def write_build(path, spec, kind):
    """Write a generated build file to path (mode 0600); return its record."""
    text = generate(spec, kind)
    data = text.encode('utf-8')
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    _write_private(target,data)
    return dict(name=target.name, size=len(data),
                sha256=hashlib.sha256(data).hexdigest(), kind=kind)
