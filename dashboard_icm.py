"""Dashboard actions for ICM context memory and folder-workspaces.

Local owner only for mutations; `icmStatus` and `icmRead` are read-only and
stay within the selected session's memory directory. All paths are confined
with icm_core's realpath checks; no shell is ever invoked.
"""
from pathlib import Path

ICM_ACTIONS = frozenset({
    'icmStatus', 'icmRead', 'icmEdit', 'icmTidy', 'icmMeasure', 'icmWorkspaceList',
    'icmWorkspaceBuild', 'icmWorkspaceStatus', 'icmWorkspaceCheck', 'icmWorkspaceArchive',
    'icmWorkspaceSave', 'icmWorkspaceBrief', 'icmWorkspaceAudit', 'icmQuotes', 'icmViz',
    'icmRestructurePlan', 'icmSystemMap',
})
ICM_MUTATIONS = frozenset({'icmEdit', 'icmTidy', 'icmWorkspaceBuild', 'icmWorkspaceCheck',
                           'icmWorkspaceSave', 'icmWorkspaceArchive', 'icmViz',
                           'icmRestructurePlan'})

MAX_WORKSPACES = 60
MAX_PLAN_ROWS = 120


def _settings(cfg):
    icm = cfg.get('icm') if isinstance(cfg.get('icm'), dict) else {}
    budget = icm.get('budget_chars', 1200)
    if type(budget) is not int or not 300 <= budget <= 16000:
        budget = 1200
    keep_days = icm.get('keep_days', 90)
    if type(keep_days) is not int or not 7 <= keep_days <= 3650:
        keep_days = 90
    return {'enabled': icm.get('enabled', True) is not False,
            'budget_chars': budget, 'keep_days': keep_days}


def _workspace_base(cfg):
    import icm_memory
    return icm_memory.root(cfg)


def _workspace_folder(cfg):
    import icm_memory
    return icm_memory.workspace_base(icm_memory.root(cfg))


def _named_workspace(cfg, name):
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
        raise ValueError('Give the workspace a name of 1-80 characters.')
    folder = _workspace_folder(cfg)
    folder.mkdir(parents=True, exist_ok=True)
    import icm_workspace
    return folder, icm_workspace.workspace_path(folder, name)


def handle_icm(req, cfg, session, preview=False):
    action = req['action']
    if action not in ICM_ACTIONS:
        raise ValueError('Unknown ICM action.')
    if action in ICM_MUTATIONS and preview:
        raise ValueError('ICM changes are local-only in shared preview.')
    import icm_core
    import icm_memory
    import icm_workspace

    settings = _settings(cfg)
    base = _workspace_base(cfg)

    if action == 'icmStatus':
        summary = icm_memory.stats(base, session, budget_chars=settings['budget_chars'])
        summary['enabled'] = settings['enabled']
        summary['budget_chars'] = settings['budget_chars']
        summary['keep_days'] = settings['keep_days']
        return summary

    if action == 'icmTidy':
        result = icm_memory.consolidate(base, session, keep_days=settings['keep_days'])
        if not result.get('tidied'):
            raise ValueError('No context memory yet for this workspace.')
        return result

    if action == 'icmRead':
        path = icm_core.safe_relative(req.get('path', ''), allow_root=False)
        if not path.endswith('.md'):
            raise ValueError('Only markdown files in the memory can be read.')
        ws = icm_core.Workspace(icm_memory.session_root(base, session))
        text = ws.read_file(path)
        if text.startswith(('No such file:', 'Error:')):
            raise ValueError(text)
        return {'path': path, 'text': text}

    if action == 'icmMeasure':
        question = req.get('question') if isinstance(req.get('question'), str) else ''
        return icm_memory.measure(base, session, question[:400],
                                  budget_chars=settings['budget_chars'])

    if action == 'icmEdit':
        result = icm_memory.rewrite_leaf(base, session, req.get('path'), req.get('content', ''))
        return {'saved': True, **result}

    if action == 'icmWorkspaceList':
        folder = _workspace_folder(cfg)
        items = []
        if folder.is_dir():
            for entry in sorted(p for p in folder.iterdir() if p.is_dir())[:MAX_WORKSPACES]:
                s = icm_core.status(entry)
                items.append({'name': entry.name, 'status': s})
        return {'workspaces': items, 'root': str(folder)}

    if action == 'icmWorkspaceBuild':
        folder, path = _named_workspace(cfg, req.get('name'))
        stages = req.get('stages')
        if stages is not None and (not isinstance(stages, list) or len(stages) > 8
                                   or not all(isinstance(s, str) for s in stages)):
            raise ValueError('stages must be a list of at most 8 short names.')
        import icm_forms
        form = req.get('form') if isinstance(req.get('form'), str) else 'pipeline'
        if form not in icm_forms.FORMS:
            raise ValueError('Unknown form; use one of: ' + ', '.join(icm_forms.FORMS))
        built = icm_workspace.build(folder, req.get('name'), stages=stages, form=form,
                                    description=str(req.get('description') or ''))
        if len(built['files']) > 120:
            built['files'] = built['files'][:120]
        return built

    if action == 'icmWorkspaceStatus':
        _, path = _named_workspace(cfg, req.get('name'))
        if not path.is_dir():
            raise ValueError('No workspace with that name.')
        return {'name': path.name, 'status': icm_core.status(path), 'walk': icm_core.walk_test(path)}

    if action == 'icmWorkspaceBrief':
        _, path = _named_workspace(cfg, req.get('name'))
        if not path.is_dir():
            raise ValueError('No workspace with that name.')
        return icm_workspace.brief(path, budget_chars=6000)

    if action == 'icmWorkspaceSave':
        _, path = _named_workspace(cfg, req.get('name'))
        if not path.is_dir():
            raise ValueError('No workspace with that name.')
        return icm_workspace.save_output(path, req.get('content'))

    if action == 'icmWorkspaceAudit':
        _, path = _named_workspace(cfg, req.get('name'))
        if not path.is_dir():
            raise ValueError('No workspace with that name.')
        import icm_forms
        return icm_forms.forms_report(path)

    if action == 'icmQuotes':
        _, path = _named_workspace(cfg, req.get('name'))
        if not path.is_dir():
            raise ValueError('No workspace with that name.')
        import icm_quotes
        return icm_quotes.check(path)

    if action == 'icmViz':
        _, path = _named_workspace(cfg, req.get('name'))
        if not path.is_dir():
            raise ValueError('No workspace with that name.')
        import icm_forms
        import icm_viz
        written = icm_viz.write(path, report=icm_forms.forms_report(path))
        html = icm_viz.render(path, report=icm_forms.forms_report(path))
        return {**written, 'html': html}

    if action == 'icmSystemMap':
        raw = req.get('path') or '.'
        root = Path(__file__).resolve().parent
        target = (root / icm_core.safe_relative(raw)).resolve()
        if target != root and not str(target).startswith(str(root) + '/'):
            raise ValueError('Only folders inside the Grove installation can be mapped.')
        if not target.is_dir():
            raise ValueError('Folder does not exist.')
        return icm_workspace.system_map(target)

    if action == 'icmWorkspaceCheck':
        _, path = _named_workspace(cfg, req.get('name'))
        if not path.is_dir():
            raise ValueError('No workspace with that name.')
        return icm_workspace.check(path, req.get('verdict'),
                                   stage=req.get('stage'), detail=str(req.get('detail') or ''))

    if action == 'icmWorkspaceArchive':
        _, path = _named_workspace(cfg, req.get('name'))
        if not path.is_dir():
            raise ValueError('No workspace with that name.')
        return icm_workspace.archive(path)

    if action == 'icmRestructurePlan':
        raw = req.get('path') or '.'
        root = Path(__file__).resolve().parent
        target = (root / icm_core.safe_relative(raw)).resolve()
        if target != root and not str(target).startswith(str(root) + '/'):
            raise ValueError('Only folders inside the Grove installation can be audited.')
        if not target.is_dir():
            raise ValueError('Folder does not exist.')
        plan = icm_workspace.plan_restructure(target)
        if len(plan['proposal']) > MAX_PLAN_ROWS:
            plan['proposal'] = plan['proposal'][:MAX_PLAN_ROWS]
            plan['truncated'] = True
        return plan
    raise ValueError('Unknown ICM action.')
