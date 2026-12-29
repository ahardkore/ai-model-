"""Coding-workspace application actions, independent of HTTP transport.

Caller owns authentication, assistant serialization and runtime readiness.
Dependencies are explicit; this module never writes HTTP responses or chooses
locks. Workspace methods retain their path, session and proposal checks.
"""

CODING_ACTIONS = frozenset({
    'codeInfo', 'codeRead', 'codeDraft', 'codeDraftBatch', 'codeFiles',
    'codeRun', 'codeRunDraft', 'codeRecover', 'codeInspect', 'codeExplain',
    'codeApply', 'codeDiscard', 'codeRevise', 'codeImprove', 'codeRea', 'codeCommand',
    'reaAcknowledge', 'reaRevokeAck',
})


def _rea_resolved(code_workspace, relative):
    if not isinstance(relative, str) or not relative.strip():
        raise ValueError('Choose a path in the coding workspace.')
    root = code_workspace.root.resolve()
    target = (root / relative).resolve()
    if not target.is_relative_to(root):
        raise ValueError('REA paths must stay inside the coding workspace.')
    return root, target


def _rea_file(code_workspace, relative):
    root, target = _rea_resolved(code_workspace, relative)
    if target == root or target.is_symlink() or not target.is_file():
        raise ValueError('Choose an existing file in the coding workspace.')
    return str(target)


def _rea_dir(code_workspace, relative, *, allow_root=False):
    root, target = _rea_resolved(code_workspace, relative)
    if (target == root and not allow_root) or target.is_symlink() or not target.is_dir():
        raise ValueError('Choose an existing subdirectory of the coding workspace.')
    return str(target)


def _rea_destination(code_workspace, relative):
    root, target = _rea_resolved(code_workspace, relative)
    if target == root or target.exists() or target.parent.is_symlink() or not target.parent.is_dir():
        raise ValueError('Choose a new destination file inside the coding workspace.')
    return str(target)


def _rea_gate_root(bot):
    from pathlib import Path
    cfg = getattr(bot, 'cfg', None)
    root = cfg.get('chat_routing_root') if isinstance(cfg, dict) else None
    base = Path(root) if isinstance(root, str) and root else Path('grove-data')
    return base/'improvement'


def handle_coding(req, *, code_workspace, bot, preview):
    action, session = req['action'], req['session']
    if action not in CODING_ACTIONS:
        raise ValueError('Unknown coding action')
    if preview or code_workspace is None:
        raise ValueError('Coding workspace is disabled. An administrator must configure GROVE_PROJECT_ROOT on the local dashboard.')
    if action == 'codeInfo':
        from code_runner import available
        from coding_skills import catalog
        ready, detail = available()
        return dict(root=str(code_workspace.root), test_ready=ready, test_detail=detail if not ready else 'Configured; image and Docker will be checked when run.', coding_skills=catalog())
    if action == 'codeFiles':
        return code_workspace.list_files()
    if action == 'codeRecover':
        return code_workspace.recover_proposals(session, req.get('proposals'))
    if action == 'codeInspect':
        return code_workspace.inspect(req.get('path'), req.get('strings', False), req.get('source', False))
    if action == 'codeExplain':
        answer = bot.explain_code_inspection(req.get('model'), req.get('report'), req.get('question', ''))
        return dict(answer=answer)
    if action == 'codeRun':
        from code_runner import run_tests
        return run_tests(code_workspace)
    if action == 'codeRunDraft':
        from code_runner import run_tests
        drafts = code_workspace.draft_changes(session, req.get('proposals'))
        return run_tests(code_workspace, drafts=drafts)
    if action == 'codeCommand':
        # Owner-invoked only: one bounded argv in the same isolated,
        # network-none, read-only snapshot container as tests. Models never
        # choose this command; autonomous code execution stays proposal-based.
        from code_runner import run_command
        drafts = code_workspace.draft_changes(session, req.get('proposals')) if req.get('proposals') else {}
        return run_command(code_workspace, req.get('command'), drafts=drafts)
    if action == 'codeDraftBatch':
        targets, references = (req.get('paths'), req.get('references', []))
        if not isinstance(targets, list) or not 1 <= len(targets) <= 8 or (not all((isinstance(x, str) for x in targets))) or (len(set(targets)) != len(targets)):
            raise ValueError('Choose one to eight unique target paths.')
        if not isinstance(references, list) or len(references) > 8 or (not all((isinstance(x, str) for x in references))) or (len(set(references)) != len(references)) or set(references) & set(targets):
            raise ValueError('Choose up to eight unique reference paths, separate from targets.')
        originals = {path: code_workspace.read(path) for path in targets}
        context = {path: code_workspace.read(path) for path in references}
        if any((text is None for text in context.values())):
            raise ValueError('Reference files must already exist.')
        result = bot.propose_code_batch(req.get('model'), req.get('request'), originals, context)
        changes = [(name, originals[name], result[name]) for name in targets]
        return dict(proposals=code_workspace.propose_batch(session, changes))
    if action == 'codeRead':
        content = code_workspace.read(req.get('path'))
        return dict(exists=content is not None, content=content)
    if action == 'codeDraft':
        name = req.get('path')
        before = code_workspace.read(name)
        content = bot.propose_code(req.get('model'), name, req.get('request'), before)
        return code_workspace.propose(session, name, before, content)
    if action == 'codeRevise':
        return code_workspace.revise(session, req.get('proposal'), req.get('content'))
    if action == 'codeImprove':
        token, feedback = (req.get('proposal'), req.get('feedback'))
        if not isinstance(feedback, str) or not feedback.strip() or len(feedback) > 4000:
            raise ValueError('Describe the revision (up to 4,000 characters).')
        item = code_workspace.get_proposal(session, token)
        _, _, name, before, draft = item
        if code_workspace.read(name) != before:
            raise ValueError('The file changed since review. Make a new proposal before applying.')
        request = 'Revise the proposed draft according to this feedback: ' + feedback
        content = bot.propose_code(req.get('model'), name, request, draft)
        return code_workspace.revise(session, token, content)
    if action == 'reaAcknowledge':
        if req.get('acknowledge') is not True:
            raise ValueError('REA gated operations need your explicit legal acknowledgment first.')
        import rea_tools
        return dict(gated=rea_tools.acknowledge(_rea_gate_root(bot)))
    if action == 'reaRevokeAck':
        import rea_tools
        return dict(gated=rea_tools.revoke_acknowledgment(_rea_gate_root(bot)))
    if action == 'codeRea':
        # Bounded REA operations only (rea_tools): pinned version, fixed argv,
        # no downloads/setup, no target execution. REA itself runs outside the
        # sandbox, so targets are limited to the owner-configured workspace.
        import rea_tools
        operation = req.get('operation')
        if operation == 'status':
            result = rea_tools.status()
            result['gated'] = rea_tools.acknowledgment_status(_rea_gate_root(bot))
            result['gated_operations'] = len(rea_tools.GATED_COMMANDS)
            result['gated_commands'] = sorted(rea_tools.GATED_COMMANDS)
            return result
        if operation == 'providers':
            return rea_tools.providers()
        if operation == 'inspect_js':
            name = req.get('path')
            content = code_workspace.read(name)
            if content is None:
                raise ValueError('Choose an existing JavaScript file in the coding workspace.')
            return rea_tools.inspect_javascript(content, name)
        if operation == 'analyze_dir':
            return rea_tools.analyze_directory(_rea_dir(code_workspace, req.get('path')))
        if operation == 'view':
            return rea_tools.inspect_view(req.get('evidence'), req.get('view') or {'kind': 'summary'})
        if operation == 'capabilities':
            return rea_tools.capabilities()
        if operation == 'doctor_provider':
            return rea_tools.doctor_provider(req.get('provider'))
        if operation == 'mcp_doctor':
            return rea_tools.mcp_doctor()
        if operation == 'inspect_managed_artifact':
            return rea_tools.inspect_managed_artifact(_rea_file(code_workspace, req.get('path')))
        if operation == 'inspect_managed_members':
            return rea_tools.inspect_managed_members(_rea_file(code_workspace, req.get('path')), req.get('types') or ())
        if operation == 'inspect_sqlite_database':
            return rea_tools.inspect_sqlite_database(_rea_file(code_workspace, req.get('path')), req.get('table'), req.get('row_limit'))
        if operation == 'inspect_go_binary':
            return rea_tools.inspect_go_binary(_rea_file(code_workspace, req.get('path')))
        if operation == 'inspect_rust_binary':
            return rea_tools.inspect_rust_binary(_rea_file(code_workspace, req.get('path')))
        if operation == 'analyze_native':
            return rea_tools.analyze_native(_rea_file(code_workspace, req.get('path')), req.get('provider'))
        if operation == 'search_native':
            return rea_tools.search_native(_rea_file(code_workspace, req.get('path')), req.get('query'), req.get('provider'))
        if operation == 'function_dossier':
            return rea_tools.function_dossier(_rea_file(code_workspace, req.get('path')), req.get('target'), req.get('provider'))
        if operation == 'decompile':
            return rea_tools.decompile(_rea_file(code_workspace, req.get('path')), req.get('address'), req.get('provider'))
        if operation == 'xrefs':
            return rea_tools.xrefs(_rea_file(code_workspace, req.get('path')), req.get('address'), req.get('provider'))
        if operation == 'trace':
            return rea_tools.trace(_rea_file(code_workspace, req.get('path')), req.get('query'), req.get('provider'))
        if operation == 'instructions':
            return rea_tools.instructions(_rea_file(code_workspace, req.get('path')), req.get('address'), req.get('provider'))
        if operation == 'evidence_import':
            return rea_tools.evidence_import(_rea_file(code_workspace, req.get('path')))
        if operation == 'evidence_export':
            return rea_tools.evidence_export(_rea_file(code_workspace, req.get('path')),
                                             _rea_destination(code_workspace, req.get('destination')))
        if operation == 'compare_evidence':
            return rea_tools.compare_evidence(_rea_file(code_workspace, req.get('path')),
                                              _rea_file(code_workspace, req.get('other')))
        if operation == 'gated':
            gate = _rea_gate_root(bot)
            rea_tools.require_acknowledged(gate)
            return rea_tools.gated_command(req.get('command'), req.get('args') or (),
                                           acknowledged=True, timeout=req.get('timeout', 300))
        if operation == 'import_reference_source':
            return rea_tools.import_reference_source(_rea_dir(code_workspace, req.get('path'), allow_root=True),
                                                     req.get('outline_depth', 2))
        raise ValueError('Unknown REA operation.')
    if action == 'codeApply':
        return dict(path=code_workspace.apply(session, req.get('proposal')))
    code_workspace.discard(session, req.get('proposal'))
    return dict(discarded=True)
