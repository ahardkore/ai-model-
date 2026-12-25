"""Coding-workspace application actions, independent of HTTP transport.

Caller owns authentication, assistant serialization and runtime readiness.
Dependencies are explicit; this module never writes HTTP responses or chooses
locks. Workspace methods retain their path, session and proposal checks.
"""

CODING_ACTIONS = frozenset({
    'codeInfo', 'codeRead', 'codeDraft', 'codeDraftBatch', 'codeFiles',
    'codeRun', 'codeRunDraft', 'codeRecover', 'codeInspect', 'codeExplain',
    'codeApply', 'codeDiscard', 'codeRevise', 'codeImprove',
})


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
    if action == 'codeApply':
        return dict(path=code_workspace.apply(session, req.get('proposal')))
    code_workspace.discard(session, req.get('proposal'))
    return dict(discarded=True)
