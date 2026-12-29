"""Coding-workspace application actions, independent of HTTP transport.

Caller owns authentication, assistant serialization and runtime readiness.
Dependencies are explicit; this module never writes HTTP responses or chooses
locks. Workspace methods retain their path, session and proposal checks.
"""

CODING_ACTIONS = frozenset({
    'codeInfo', 'codeRead', 'codeDraft', 'codeDraftBatch', 'codeFiles',
    'codeRun', 'codeRunDraft', 'codeCoverage', 'codeProfile', 'codeRecover', 'codeInspect', 'codeExplain',
    'codeApply', 'codeDiscard', 'codeRevise', 'codeImprove', 'codeRea', 'codeCommand',
    'reaAcknowledge', 'reaRevokeAck', 'reaAdminister', 'reaMcpStatus', 'reaMcpTools', 'reaMcpCall',
    'downloadQuarantine', 'quarantineList', 'openapiCatalog', 'pdfWrite',
    'chartWrite', 'docxWrite', 'xlsxWrite', 'epubWrite', 'pptxWrite', 'odtWrite', 'notebookWrite',
    'docWrite', 'mdWrite', 'pngWrite', 'wavWrite', 'convertWrite', 'buildWrite', 'templateWrite',
    'exploitPoc', 'replicaWrite', 'hostModWrite', 'persistWrite', 'credential', 'mail', 'cognitionAnalyze',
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


def _artifact_target(code_workspace, req, suffix):
    # Generated artifacts land mode 0600 under artifacts/ with a sanitized
    # basename; the requested name can never escape the workspace.
    from pathlib import Path
    stem = Path(str(req.get('name') or '')).name.strip()
    if stem.endswith(suffix):
        stem = stem[:-len(suffix)].strip()
    if not stem or stem in ('.', '..'):
        raise ValueError('Give the artifact a name.')
    return Path(code_workspace.root)/'artifacts'/(stem + suffix)


def _artifact_dir(code_workspace, req):
    # Bundle kinds (hostmods/persistence) land in a named subdirectory of
    # artifacts/; same sanitization as _artifact_target, no suffix.
    from pathlib import Path
    stem = Path(str(req.get('name') or '')).name.strip()
    if not stem or stem in ('.', '..'):
        raise ValueError('Give the artifact a name.')
    return Path(code_workspace.root)/'artifacts'/stem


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
    # REA administration/session actions do not touch workspace files, so
    # they stay reachable where the coding workspace itself is unavailable
    # (that includes Windows, where CodeWorkspace is POSIX-only).
    # Workspace-bound actions keep the restriction.
    _rea_admin = action in ('reaAcknowledge', 'reaRevokeAck', 'reaAdminister', 'reaMcpStatus', 'reaMcpTools', 'reaMcpCall')
    if preview or (code_workspace is None and not _rea_admin):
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
    if action == 'codeProfile':
        # Owner-invoked only: same isolated snapshot as codeRun, plus
        # cProfile timings of the project files. See code_runner.
        from code_runner import run_profile
        return run_profile(code_workspace)
    if action == 'codeCoverage':
        # Owner-invoked only: same isolated snapshot as codeRun, plus
        # stdlib-trace line coverage of the project files. See code_runner.
        from code_runner import run_coverage
        return run_coverage(code_workspace)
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
        import rea_mcp
        import rea_tools
        gate = _rea_gate_root(bot)
        gated = rea_tools.acknowledge(gate)
        admin = rea_tools.admin_status(gate)
        if not (admin['saved'] and not admin['enabled']):
            rea_mcp.unlock(gate)
        return dict(gated=gated, mcp=rea_mcp.status(gate))
    if action == 'reaRevokeAck':
        import rea_mcp
        import rea_tools
        gated = rea_tools.revoke_acknowledgment(_rea_gate_root(bot))
        rea_mcp.lock()
        return dict(gated=gated, mcp=rea_mcp.status(_rea_gate_root(bot)))
    if action == 'reaAdminister':
        # Administrator switch (owner action in the local dashboard; shared
        # preview never reaches here). Enabling may download+install the
        # pinned rea-agents per-user into Grove's private folder — this
        # explicit toggle is the confirmation. The legal acknowledgment
        # above remains a separate gate and is not touched.
        import rea_mcp
        import rea_tools
        gate = _rea_gate_root(bot)
        result = rea_tools.administer(gate, enabled=req.get('enabled') is True)
        if not result['enabled']:
            rea_mcp.lock()
        elif rea_tools.acknowledgment_status(gate)['acknowledged']:
            rea_mcp.unlock(gate)
        return dict(admin=rea_tools.admin_status(gate), rea=result['rea'], mcp=rea_mcp.status(gate))
    if action == 'reaMcpStatus':
        import rea_mcp
        import rea_tools
        result = rea_mcp.status(_rea_gate_root(bot))
        result['rea'] = rea_tools.availability(_rea_gate_root(bot))
        result['admin'] = rea_tools.admin_status(_rea_gate_root(bot))
        result['gated'] = rea_tools.acknowledgment_status(_rea_gate_root(bot))
        return result
    if action == 'reaMcpTools':
        import rea_mcp
        import rea_tools
        rea_tools.require_acknowledged(_rea_gate_root(bot))
        rea_mcp.unlock(_rea_gate_root(bot))
        return rea_mcp.list_tools(refresh=req.get('refresh') is True, gate_root=_rea_gate_root(bot))
    if action == 'reaMcpCall':
        import rea_mcp
        import rea_tools
        rea_tools.require_acknowledged(_rea_gate_root(bot))
        rea_mcp.unlock(_rea_gate_root(bot))
        # The owner invoked this action explicitly, which is the per-invocation
        # confirmation installer-class tools require (see rea_mcp.INSTALLER_TOOLS).
        return rea_mcp.call_tool(req.get('tool'), req.get('arguments') or {}, timeout=req.get('timeout', 300),
                                 installer_confirmed=True, gate_root=_rea_gate_root(bot))
    if action == 'downloadQuarantine':
        # Owner-invoked action == explicit approval to land this file in
        # quarantine (see quarantine_download). Never executed or installed.
        from pathlib import Path
        import quarantine_download
        root = Path(code_workspace.root)/'.grove-quarantine'
        record = quarantine_download.download(
            req.get('url'), root, approved_by_owner=True,
            max_bytes=req.get('max_bytes') or quarantine_download.MAX_DOWNLOAD_BYTES)
        record['path'] = '.grove-quarantine/' + record['name']
        return record
    if action == 'quarantineList':
        from pathlib import Path
        import quarantine_download
        return quarantine_download.list_quarantine(Path(code_workspace.root)/'.grove-quarantine')
    if action == 'openapiCatalog':
        # Bounded, read-only inspection of an OpenAPI 3.x spec: inline text
        # or a workspace file (e.g. a quarantined download). No network calls.
        import openapi_tools
        path = req.get('path')
        if isinstance(path, str) and path.strip():
            from pathlib import Path
            raw = Path(_rea_file(code_workspace, path)).read_bytes()
            if len(raw) > openapi_tools.MAX_SPEC_BYTES:
                raise ValueError('Spec exceeds the 2 MiB limit.')
            text = raw.decode('utf-8', 'replace')
        elif isinstance(req.get('text'), str) and req['text'].strip():
            text = req['text']
        else:
            raise ValueError('Provide spec text or a workspace path.')
        return openapi_tools.extract_operations(openapi_tools.load_spec_text(text))
    if action == 'pdfWrite':
        # Owner-invoked document generation into artifacts/ (mode 0600,
        # data only — never executed). See pdfgen.
        import pdfgen
        title = req.get('title') if isinstance(req.get('title'), str) and req['title'].strip() else 'Grove document'
        record = pdfgen.write_pdf(_artifact_target(code_workspace, req, '.pdf'), req.get('text') or '', title)
        record['path'] = 'artifacts/' + record['name']
        return record
    if action == 'chartWrite':
        # Owner-invoked SVG chart into artifacts/ (mode 0600, data only).
        # The spec is JSON in `text`: {"type": "bar"|"line"|"scatter", ...}.
        # See charts.
        import json
        import charts
        try:
            spec = json.loads(req.get('text') or '')
        except (TypeError, ValueError) as exc:
            raise ValueError('Chart spec must be JSON text.') from exc
        record = charts.write_svg(_artifact_target(code_workspace, req, '.svg'), spec)
        record['path'] = 'artifacts/' + record['name']
        return record
    if action == 'docxWrite':
        # Owner-invoked Word document into artifacts/ (mode 0600, data
        # only — never executed). See docxgen.
        import docxgen
        title = req.get('title') if isinstance(req.get('title'), str) and req['title'].strip() else 'Grove document'
        record = docxgen.write_docx(_artifact_target(code_workspace, req, '.docx'), req.get('text') or '', title)
        record['path'] = 'artifacts/' + record['name']
        return record
    if action == 'xlsxWrite':
        # Owner-invoked spreadsheet into artifacts/ (mode 0600, data
        # only — never executed). The rows are JSON in `text`: a list of
        # row lists of str/int/float/bool/null cells. See xlsxgen.
        import json
        import xlsxgen
        try:
            rows = json.loads(req.get('text') or '')
        except (TypeError, ValueError) as exc:
            raise ValueError('Spreadsheet rows must be JSON text.') from exc
        record = xlsxgen.write_xlsx(_artifact_target(code_workspace, req, '.xlsx'), rows)
        record['path'] = 'artifacts/' + record['name']
        return record
    if action == 'epubWrite':
        # Owner-invoked ebook into artifacts/ (mode 0600, data only).
        # Lines starting with "# " become chapters. See epubgen.
        import epubgen
        title = req.get('title') if isinstance(req.get('title'), str) and req['title'].strip() else 'Grove document'
        author = req.get('author') if isinstance(req.get('author'), str) and req['author'].strip() else 'Grove'
        record = epubgen.write_epub(_artifact_target(code_workspace, req, '.epub'), req.get('text') or '', title, author)
        record['path'] = 'artifacts/' + record['name']
        return record
    if action == 'pptxWrite':
        # Owner-invoked presentation into artifacts/ (mode 0600, data
        # only — never executed). The slides are JSON in `text`: a list
        # of {"title": ..., "bullets": [...]} objects (or title strings).
        # See pptxgen.
        import json
        import pptxgen
        try:
            slides = json.loads(req.get('text') or '')
        except (TypeError, ValueError) as exc:
            raise ValueError('Slides must be JSON text.') from exc
        record = pptxgen.write_pptx(_artifact_target(code_workspace, req, '.pptx'), slides)
        record['path'] = 'artifacts/' + record['name']
        return record
    if action == 'odtWrite':
        # Owner-invoked ODF text document into artifacts/ (mode 0600,
        # data only — never executed). Lines starting with "# " become
        # headings. See odtgen.
        import odtgen
        title = req.get('title') if isinstance(req.get('title'), str) and req['title'].strip() else 'Grove document'
        record = odtgen.write_odt(_artifact_target(code_workspace, req, '.odt'), req.get('text') or '', title)
        record['path'] = 'artifacts/' + record['name']
        return record
    if action == 'notebookWrite':
        # Owner-invoked Jupyter notebook into artifacts/ (mode 0600,
        # data only — never executed by Grove). The cells are JSON in
        # `text`: a list of {"type": "markdown"|"code", "source": ...}
        # objects (or bare markdown strings). See nbgen.
        import json
        import nbgen
        try:
            cells = json.loads(req.get('text') or '')
        except (TypeError, ValueError) as exc:
            raise ValueError('Notebook cells must be JSON text.') from exc
        record = nbgen.write_notebook(_artifact_target(code_workspace, req, '.ipynb'), cells)
        record['path'] = 'artifacts/' + record['name']
        return record
    if action == 'docWrite':
        # Owner-invoked API documentation into artifacts/ (mode 0600,
        # data only). `text` is Python source; the optional title is
        # the source filename shown in the heading. See docgen.
        import docgen
        stem = str(req.get('name') or 'module')
        label = req.get('title') if isinstance(req.get('title'), str) and req['title'].strip() else (stem if stem.endswith('.py') else stem + '.py')
        record = docgen.write_doc(_artifact_target(code_workspace, req, '.md'), req.get('text') or '', label)
        record['path'] = 'artifacts/' + record['name']
        return record
    if action == 'mdWrite':
        # Owner-invoked Markdown -> standalone HTML into artifacts/
        # (mode 0600, data only; source markup is escaped, never
        # passed through). See mdhtml.
        import mdhtml
        title = req.get('title') if isinstance(req.get('title'), str) and req['title'].strip() else 'Document'
        record = mdhtml.write_html(_artifact_target(code_workspace, req, '.html'), req.get('text') or '', title)
        record['path'] = 'artifacts/' + record['name']
        return record
    if action == 'pngWrite':
        # Owner-invoked PNG pattern image into artifacts/ (mode 0600,
        # data only). The spec is JSON in `text`:
        # {"width":..,"height":..,"pattern":"solid"|"checker"|"stripes"|"gradient",
        #  "color":[r,g,b],"color2":[r,g,b],"cell":..}. See pnggen.
        import json
        import pnggen
        try:
            spec = json.loads(req.get('text') or '')
        except (TypeError, ValueError) as exc:
            raise ValueError('Image spec must be JSON text.') from exc
        record = pnggen.write_png(_artifact_target(code_workspace, req, '.png'), spec)
        record['path'] = 'artifacts/' + record['name']
        return record
    if action == 'wavWrite':
        # Owner-invoked synthesized tone track into artifacts/
        # (mode 0600, data only). The notes are JSON in `text`: a list
        # of {"freq":..,"duration":..,"wave":"sine"|"square","volume":..}
        # or {"rest":true,"duration":..}. See wavgen.
        import json
        import wavgen
        try:
            notes = json.loads(req.get('text') or '')
        except (TypeError, ValueError) as exc:
            raise ValueError('Notes must be JSON text.') from exc
        record = wavgen.write_wav(_artifact_target(code_workspace, req, '.wav'), notes,
                                  req.get('sample_rate') or 8000)
        record['path'] = 'artifacts/' + record['name']
        return record
    if action == 'convertWrite':
        # Owner-invoked multi-format conversion into artifacts/
        # (mode 0600, data only). `target` picks the format; structured
        # targets take JSON in `text` (slides/rows/spec/notes/cells).
        # See format_convert.
        import format_convert as converter
        data, suffix = converter.convert(req.get('text') or '', req.get('target'),
                                         title=req.get('title') if isinstance(req.get('title'), str) else 'Grove document')
        record = converter.write_data(_artifact_target(code_workspace, req, suffix), data)
        record['path'] = 'artifacts/' + record['name']
        return record
    if action == 'buildWrite':
        # Owner-invoked build-file generation into artifacts/
        # (mode 0600, data only). `text` is a JSON spec; `kind` selects
        # pyproject.toml or Makefile. See buildgen.
        import json
        import buildgen
        kind = req.get('kind')
        if kind not in ('pyproject', 'makefile'):
            raise ValueError("Build kind must be 'pyproject' or 'makefile'.")
        try:
            spec = json.loads(req.get('text') or '')
        except (TypeError, ValueError) as exc:
            raise ValueError('Build spec must be JSON text.') from exc
        if kind == 'makefile':
            from pathlib import Path
            stem = Path(str(req.get('name') or '')).name.strip()
            if not stem or stem in ('.', '..'):
                raise ValueError('Give the artifact a name.')
            target = Path(code_workspace.root)/'artifacts'/stem
        else:
            target = _artifact_target(code_workspace, req, '.toml')
        record = buildgen.write_build(target, spec, kind)
        record['path'] = 'artifacts/' + record['name']
        return record
    if action == 'templateWrite':
        # Owner-invoked safe template rendering into artifacts/ (mode
        # 0600, data only). `text` is the template; `values` is a JSON
        # object of scalars (dotted keys traverse nested objects).
        # See templates.
        import json
        import templates
        try:
            values = json.loads(req.get('values') or '{}')
        except (TypeError, ValueError) as exc:
            raise ValueError('Template values must be a JSON object.') from exc
        if not isinstance(values, dict):
            raise ValueError('Template values must be a JSON object.')
        record = templates.write_template(_artifact_target(code_workspace, req, '.txt'),
                                          req.get('text') or '', values,
                                          escape_html=bool(req.get('escape_html')))
        record['path'] = 'artifacts/' + record['name']
        return record
    if action == 'exploitPoc':
        # Gated tier (owner-directed, tranche 10): safety acknowledgment
        # required, target must be an owned/authorized hosted (public)
        # hostname. Generates a benign canary probe + mitigation report
        # as data artifacts; Grove never executes them. See exploit_poc.
        import json
        import exploit_poc
        import rea_tools
        rea_tools.require_acknowledged(_rea_gate_root(bot))
        try:
            spec = json.loads(req.get('text') or '')
        except (TypeError, ValueError) as exc:
            raise ValueError('Probe spec must be JSON text.') from exc
        record = exploit_poc.write_poc(_artifact_target(code_workspace, req, '.py'),
                                       spec, acknowledged=True)
        record['path'] = 'artifacts/' + record['name']
        return record
    if action == 'replicaWrite':
        # Gated tier (owner-directed, tranche 10): safety acknowledgment
        # plus per-invocation installer confirmation; target must be on
        # the GROVE_REPLICATION_HOSTS allowlist and resolve publicly.
        # Prepares a deterministic replica bundle + audit record; the
        # bundle never propagates itself. See replication.
        from pathlib import Path
        import replication
        import rea_tools
        rea_tools.require_acknowledged(_rea_gate_root(bot))
        source_root = Path(__file__).resolve().parent
        log_path = Path(code_workspace.root)/'artifacts'/'replication-log.jsonl'
        record = replication.write_replica(
            _artifact_target(code_workspace, req, '.zip'), source_root, req.get('target'),
            acknowledged=True,
            installer_confirmed=req.get('installer_confirmed') is True,
            log_path=log_path)
        record['path'] = 'artifacts/' + record['name']
        return record
    if action == 'hostModWrite':
        # Gated tier (owner-directed, tranche 11): acknowledgment
        # required; installer-class kinds additionally need per-call
        # installer confirmation. Renders reviewed config bundles as
        # artifacts — Grove never writes /etc, /boot, or a hypervisor
        # itself. See hostmods.
        import json
        import hostmods
        import rea_tools
        rea_tools.require_acknowledged(_rea_gate_root(bot))
        try:
            spec = json.loads(req.get('text') or '')
        except (TypeError, ValueError) as exc:
            raise ValueError('Hostmod spec must be JSON text.') from exc
        record = hostmods.write_hostmod(
            _artifact_dir(code_workspace, req), req.get('kind'), spec,
            acknowledged=True,
            installer_confirmed=req.get('installer_confirmed') is True)
        record['path'] = 'artifacts/' + record['name'] + '/'
        return record
    if action == 'persistWrite':
        # Gated tier (owner-directed, tranche 11): acknowledgment +
        # installer confirmation. Renders inspectable persistence
        # artifacts (cron/systemd timer/autostart) with rollback notes;
        # installs nothing itself. See persistence.
        import json
        import persistence
        import rea_tools
        rea_tools.require_acknowledged(_rea_gate_root(bot))
        try:
            spec = json.loads(req.get('text') or '')
        except (TypeError, ValueError) as exc:
            raise ValueError('Persistence spec must be JSON text.') from exc
        record = persistence.write_persistence(
            _artifact_dir(code_workspace, req), req.get('kind'), spec,
            acknowledged=True,
            installer_confirmed=req.get('installer_confirmed') is True)
        record['path'] = 'artifacts/' + record['name'] + '/'
        return record
    if action == 'credential':
        # Gated tier (owner-directed, tranche 11): acknowledgment
        # required for every operation. Values live only in the
        # encrypted vault (gate root); audit events name credentials
        # but never carry values or passphrases. See credentials.
        import credentials
        import rea_tools
        rea_tools.require_acknowledged(_rea_gate_root(bot))
        gate = _rea_gate_root(bot)
        vault = gate/'credential-vault.enc'
        audit = gate/'credential-audit.jsonl'
        operation, passphrase = req.get('operation'), req.get('passphrase')
        if operation == 'set':
            return credentials.set_credential(
                vault, req.get('credential_name'), req.get('secret'), passphrase,
                ttl_days=req.get('ttl_days'), audit_path=audit)
        if operation == 'get':
            value = credentials.get_credential(
                vault, req.get('credential_name'), passphrase, audit_path=audit)
            return dict(name=req.get('credential_name'), value=value)
        if operation == 'list':
            return dict(credentials=credentials.list_credentials(vault, passphrase))
        if operation == 'delete':
            return credentials.delete_credential(
                vault, req.get('credential_name'), passphrase, audit_path=audit)
        if operation == 'rotate':
            return credentials.rotate_passphrase(
                vault, passphrase, req.get('new_passphrase'), audit_path=audit)
        raise ValueError("Credential operation must be 'set', 'get', 'list', 'delete', or 'rotate'.")
    if action == 'mail':
        # Gated tier (owner-directed, tranche 11): acknowledgment
        # required; the SMTP/IMAP password is fetched from the vault
        # with the owner-supplied passphrase and used for one TLS
        # connection only. See mail_tools.
        import json
        import credentials
        import mail_tools
        import rea_tools
        rea_tools.require_acknowledged(_rea_gate_root(bot))
        gate = _rea_gate_root(bot)
        password = credentials.get_credential(
            gate/'credential-vault.enc', req.get('credential_name'),
            req.get('passphrase'), audit_path=gate/'credential-audit.jsonl')
        operation = req.get('operation')
        if operation == 'send':
            try:
                recipients = json.loads(req.get('recipients') or '[]')
            except (TypeError, ValueError) as exc:
                raise ValueError('Recipients must be a JSON list of addresses.') from exc
            return mail_tools.send_mail(
                host=req.get('host'), port=req.get('port'),
                username=req.get('username'), password=password,
                sender=req.get('sender'), recipients=recipients,
                subject=req.get('subject') or '', body=req.get('text') or '')
        if operation == 'list':
            return mail_tools.list_mail_headers(
                host=req.get('host'), port=req.get('port'),
                username=req.get('username'), password=password,
                mailbox=req.get('mailbox') or 'INBOX',
                limit=req.get('limit') or 25)
        raise ValueError("Mail operation must be 'send' or 'list'.")
    if action == 'codeRea':
        # Bounded REA operations only (rea_tools): pinned version, fixed argv,
        # no downloads/setup. Static targets are limited to the owner-configured
        # workspace; gated/MCP operations require the stored legal acknowledgment.
        import rea_tools
        gate = _rea_gate_root(bot)
        operation = req.get('operation')
        if operation == 'status':
            result = rea_tools.status(gate)
            result['gated'] = rea_tools.acknowledgment_status(_rea_gate_root(bot))
            result['gated_operations'] = len(rea_tools.GATED_COMMANDS)
            result['gated_commands'] = sorted(rea_tools.GATED_COMMANDS)
            import rea_mcp
            result['mcp'] = rea_mcp.status(gate)
            return result
        if operation == 'providers':
            return rea_tools.providers(gate)
        if operation == 'inspect_js':
            name = req.get('path')
            content = code_workspace.read(name)
            if content is None:
                raise ValueError('Choose an existing JavaScript file in the coding workspace.')
            return rea_tools.inspect_javascript(content, name, gate_root=gate)
        if operation == 'analyze_dir':
            return rea_tools.analyze_directory(_rea_dir(code_workspace, req.get('path')), gate_root=gate)
        if operation == 'view':
            return rea_tools.inspect_view(req.get('evidence'), req.get('view') or {'kind': 'summary'}, gate_root=gate)
        if operation == 'capabilities':
            return rea_tools.capabilities(gate)
        if operation == 'doctor_provider':
            return rea_tools.doctor_provider(req.get('provider'), gate)
        if operation == 'mcp_doctor':
            return rea_tools.mcp_doctor(gate)
        if operation == 'inspect_managed_artifact':
            return rea_tools.inspect_managed_artifact(_rea_file(code_workspace, req.get('path')), gate_root=gate)
        if operation == 'inspect_managed_members':
            return rea_tools.inspect_managed_members(_rea_file(code_workspace, req.get('path')), req.get('types') or (), gate_root=gate)
        if operation == 'inspect_sqlite_database':
            return rea_tools.inspect_sqlite_database(_rea_file(code_workspace, req.get('path')), req.get('table'), req.get('row_limit'), gate_root=gate)
        if operation == 'inspect_go_binary':
            return rea_tools.inspect_go_binary(_rea_file(code_workspace, req.get('path')), gate_root=gate)
        if operation == 'inspect_rust_binary':
            return rea_tools.inspect_rust_binary(_rea_file(code_workspace, req.get('path')), gate_root=gate)
        if operation == 'analyze_native':
            return rea_tools.analyze_native(_rea_file(code_workspace, req.get('path')), req.get('provider'), gate_root=gate)
        if operation == 'search_native':
            return rea_tools.search_native(_rea_file(code_workspace, req.get('path')), req.get('query'), req.get('provider'), gate_root=gate)
        if operation == 'function_dossier':
            return rea_tools.function_dossier(_rea_file(code_workspace, req.get('path')), req.get('target'), req.get('provider'), gate_root=gate)
        if operation == 'decompile':
            return rea_tools.decompile(_rea_file(code_workspace, req.get('path')), req.get('address'), req.get('provider'), gate_root=gate)
        if operation == 'xrefs':
            return rea_tools.xrefs(_rea_file(code_workspace, req.get('path')), req.get('address'), req.get('provider'), gate_root=gate)
        if operation == 'trace':
            return rea_tools.trace(_rea_file(code_workspace, req.get('path')), req.get('query'), req.get('provider'), gate_root=gate)
        if operation == 'instructions':
            return rea_tools.instructions(_rea_file(code_workspace, req.get('path')), req.get('address'), req.get('provider'), gate_root=gate)
        if operation == 'evidence_import':
            return rea_tools.evidence_import(_rea_file(code_workspace, req.get('path')), gate_root=gate)
        if operation == 'evidence_export':
            return rea_tools.evidence_export(_rea_file(code_workspace, req.get('path')),
                                             _rea_destination(code_workspace, req.get('destination')), gate_root=gate)
        if operation == 'compare_evidence':
            return rea_tools.compare_evidence(_rea_file(code_workspace, req.get('path')),
                                              _rea_file(code_workspace, req.get('other')), gate_root=gate)
        if operation == 'gated':
            gate = _rea_gate_root(bot)
            rea_tools.require_acknowledged(gate)
            # Owner-invoked action == explicit confirmation for installer-class
            # commands (see rea_tools.INSTALLER_COMMANDS).
            return rea_tools.gated_command(req.get('command'), req.get('args') or (),
                                           acknowledged=True, installer_confirmed=True,
                                           timeout=req.get('timeout', 300), gate_root=gate)
        if operation == 'import_reference_source':
            return rea_tools.import_reference_source(_rea_dir(code_workspace, req.get('path'), allow_root=True),
                                                     req.get('outline_depth', 2), gate_root=gate)
        raise ValueError('Unknown REA operation.')
    if action == 'cognitionAnalyze':
        # Deep-intelligence lab (items 201-300): pure bounded compute over a
        # JSON spec; the tool registry lives in cognition_lab.
        import cognition_lab
        import json as _json
        try:
            spec = _json.loads(req.get('text') or '')
        except (ValueError, TypeError):
            raise ValueError('Cognition spec must be valid JSON.') from None
        return cognition_lab.analyze_tool(req.get('tool'), spec)
    if action == 'codeApply':
        return dict(path=code_workspace.apply(session, req.get('proposal')))
    code_workspace.discard(session, req.get('proposal'))
    return dict(discarded=True)
