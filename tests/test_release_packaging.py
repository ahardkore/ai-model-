"""Installer payloads include the current UI, workers and required static data."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
SPEC=importlib.util.spec_from_file_location('release_builder',ROOT/'ai-model-deliverables/packaging/build_release.py')
BUILDER=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILDER)


class ReleasePackaging(unittest.TestCase):
    def test_runtime_payload_has_assets_entrypoints_and_no_owner_data(self):
        names={name for _,name in BUILDER.release_files(ROOT)}
        for required in ('research_runtime_setup.py','web_access.py','web_documents.py','web_document_worker.py','browser_access.py','browser_worker.py','research_tasks.py','internet_research.py','dashboard_research.py','web/research.js','application_cli.py','application_planning.py','project_dependencies.py','web/applications.js','dashboard.py','grove_update.py','web/activity.js','web/autonomy_settings.js',
                         'web/dashboard.css','web/chat_routing.js','chat_routing.py','improvement.json','geo32.py','releases/v0.32/atlas.json','user_settings.py','web/user_settings.js',
                         'autonomy_checkpoint.py','autonomy_diagnostics.py','autonomy_evidence.py','autonomy_policy.py','autonomy_workflows.py','autonomy_tactics.py','tool_growth.py','system_tuning.py','dashboard_system.py','rea_mcp.py','quarantine_download.py','dashboard_coding.py','openapi_tools.py','audit_trail.py','pdfgen.py','charts.py','docxgen.py','code_lint.py','coverage_driver.py','fuzz_parsers.py','politeness.py','push_events.py','evo_tuning.py','profile_driver.py','mutation_testing.py','msgpack_codec.py','xlsxgen.py','epubgen.py','pptxgen.py','odtgen.py','nbgen.py','proptest.py','docgen.py','mdhtml.py','pnggen.py','wavgen.py','astdiff.py','convert.py','format_convert.py','refactor.py','depcheck.py','buildgen.py','templates.py','exploit_poc.py','replication.py','hostmods.py','persistence.py','credentials.py','mail_tools.py','cognition_lab.py','causal_reason.py','analogy.py','belief_revision.py','prob_graph.py','logic_tools.py','argumentation.py','temporal_spatial.py','qual_physics.py','meta_cognition.py','dyn_kg.py','episodic.py','world_model.py','ideation.py','hypothesis.py','tom_social.py','self_model.py','complexity_tools.py','design_synth.py','epistemic_constitution.py','capture_audit.py','evidence_eval.py','institutional_capture.py','value_stability.py','policy_sim.py','capture_benchmarks.py',
                         'docs/BOUNDED_AUTONOMY.md','reasoning_skills.py','reasoning_skills_applied.py',
                         'file_locks.py','autonomy_admin.py','autonomy_proposals.py','growth_benchmark.py','cluster_worker.py','cluster_history.py','book_job_worker.py',
                         'training_data_worker.py','index_job_worker.py','analysis_job_worker.py','evaluation_job_worker.py','chat_model_worker.py',
                         'studio_train.py','peripheral_process.py','worker_queue.py','countries.json','evaluation.jsonl','example.txt','conversations.jsonl',
                         'planner99.py','rank_scale99.py','transfer100.py','library93.py','travel99.py','civic99.py','prizes99.py','history99.py','football99.py','calendar99.py','numerals99.py','cluster.example.json'):
            self.assertIn(required,names)
        # The Pi Zero W edition ships its own 32-bit installer and dependency
        # notes; its profile module is reachable from dashboard.py and cpu_policy.py.
        # The low-power laptop profile and its diagnostic travel with the code
        # that reads them: dashboard.py and cpu_policy.py import the profile,
        # and grove_doctor.py is its own entry point.
        for required in ('low_power.py','grove_doctor.py','docs/LOW_POWER.md'):
            self.assertIn(required,names)
        for required in ('install-zero-w.sh','requirements-zero.txt','requirements-zero-extras.txt','pi_zero.py','docs/PI_ZERO_W.md','grove.cpp','native.cpp'):
            self.assertIn(required,names)
        self.assertNotIn('settings.json',names)
        self.assertNotIn('cluster.json',names)
        self.assertFalse(any(name.endswith(('.db','.sqlite3')) or name.startswith(('models/','grove-data/','installer-build/')) for name in names))
        self.assertEqual(len(names),len(BUILDER.release_files(ROOT)))

    def test_payload_includes_every_cognition_lab_module(self):
        # The installer payload is an import closure from dashboard.py;
        # every module behind a cognitionAnalyze tool must survive it.
        # Derived from the live registry so a future tool cannot be
        # wired into the dashboard but silently dropped from installers.
        import cognition_lab
        names = {name for _, name in BUILDER.release_files(ROOT)}
        self.assertIn('cognition_lab.py', names)
        for tool, (module, _summary) in sorted(cognition_lab.TOOLS.items()):
            self.assertIn(Path(module.__file__).name, names, tool)

    def test_payload_keeps_scripts_referenced_by_literal_paths(self):
        # A script started through a string path instead of an import is invisible
        # to the AST dependency walk, so pin those references to the payload.
        import re
        names = {name for _, name in BUILDER.release_files(ROOT)}
        pattern = re.compile(r"""with_name\(\s*['"]([A-Za-z0-9_.-]+\.py)['"]\s*\)""")
        referenced = set()
        for path in ROOT.glob('*.py'):
            if path.name not in names:
                continue
            for match in pattern.finditer(path.read_text(encoding='utf8', errors='replace')):
                referenced.add(match.group(1))
        self.assertTrue(referenced, 'expected at least one literal script reference')
        self.assertEqual(referenced - names, set(),
                         'literal script references missing from the installer payload: %s'
                         % sorted(referenced - names))

    def test_payload_matches_golden_manifest(self):
        # Exact-set golden: the subset assertions above catch removals
        # of listed files, but only an exact match catches payload
        # drift in either direction (an unlisted module silently
        # dropped, or an unintended file swept into installers).
        # Regenerate tests/payload_golden.txt (see its header) after
        # any intentional payload change.
        golden = {line.strip()
                  for line in (ROOT/'tests'/'payload_golden.txt').read_text().splitlines()
                  if line.strip() and not line.startswith('#')}
        names = {name for _, name in BUILDER.release_files(ROOT)} | {'VERSION'}
        self.assertEqual(
            names, golden,
            'payload drift — added: %s; removed: %s (regenerate tests/payload_golden.txt if intentional)'
            % (sorted(names - golden)[:10], sorted(golden - names)[:10]))

    def test_zero_w_payload_differs_from_main_only_by_models(self):
        # The Zero W edition is the same payload under a different
        # archive prefix plus bundled .grove models; pin that scope so
        # the 32-bit edition cannot silently diverge (or drop modules).
        with TemporaryDirectory() as folder:
            archive, manifest = BUILDER.build(
                ROOT, BUILDER._resolve_version(ROOT), Path(folder),
                with_models=True, model_count=0, prefix='grove-zero-w')
            self.assertTrue(manifest['models'])
            with tarfile.open(archive) as tar:
                members = set(tar.getnames())
        golden = {line.strip()
                  for line in (ROOT/'tests'/'payload_golden.txt').read_text().splitlines()
                  if line.strip() and not line.startswith('#')}
        self.assertEqual({m for m in members if not m.startswith('models/')},
                         golden)

    def test_with_models_bundles_only_models_a_zero_w_can_load(self):
        with TemporaryDirectory() as folder:
            root=Path(folder);models=root/'models';models.mkdir()
            (models/'Grove-A-v0.1.grove').write_bytes(b'x'*100)
            (models/'Grove-A-v0.2.grove').write_bytes(b'x'*90)   # newest of its family wins
            (models/'Grove-B-v1.0.grove').write_bytes(b'x'*200)
            (models/'Grove-Huge-v1.0.grove').write_bytes(b'x'*4096)  # over the ceiling: skipped
            (models/'notes.txt').write_text('not a model')
            picked=[name for _,name in BUILDER.model_files(root,count=3,max_bytes=1024)]
            self.assertEqual(picked,['models/Grove-A-v0.2.grove','models/Grove-B-v1.0.grove'])
            # Asking for one by name is explicit: too large or missing is an error, not a skip.
            with self.assertRaises(SystemExit):
                BUILDER.model_files(root,names=['Grove-Huge-v1.0'],max_bytes=1024)
            with self.assertRaises(SystemExit):
                BUILDER.model_files(root,names=['Grove-Missing'])
            with TemporaryDirectory() as empty:
                (Path(empty)/'models').mkdir()
                with self.assertRaises(SystemExit):
                    BUILDER.model_files(empty)
            # A default build still ships no models; an opt-in build puts them at the archive root.
            archive,manifest=BUILDER.build(ROOT,'9.9.8',root/'out')
            self.assertEqual(manifest['models'],[])
            with tarfile.open(archive) as tar:
                self.assertFalse(any(name.startswith('models/') for name in tar.getnames()))
            archive,manifest=BUILDER.build(ROOT,'9.9.7',root/'out',with_models=True,model_count=2)
            self.assertEqual(len(manifest['models']),2)
            for name in manifest['models']:
                path=ROOT/name
                self.assertLessEqual(path.stat().st_size,BUILDER.DEFAULT_MAX_MODEL_BYTES)
            with tarfile.open(archive) as tar:
                members=set(tar.getnames())
            self.assertTrue(set(manifest['models'])<=members)
            self.assertEqual(manifest['files'],len(members))

    def test_zero_w_edition_is_a_self_named_archive_carrying_every_model_that_fits(self):
        ceiling=BUILDER.DEFAULT_MAX_MODEL_BYTES
        expected=sorted(p.name for p in (ROOT/'models').glob('*.grove') if p.stat().st_size<=ceiling)
        self.assertGreater(len(expected),0)
        with TemporaryDirectory() as folder:
            out=Path(folder)
            archive,manifest=BUILDER.build(ROOT,'1.2.0',out,with_models=True,model_count=0,
                                           prefix='grove-zero-w')
            self.assertEqual(archive.name,'grove-zero-w-1.2.0.tar.gz')
            self.assertEqual([p.name for p in out.iterdir() if p.suffix=='.json'],
                             ['grove-zero-w-1.2.0.manifest.json'])
            self.assertEqual(sorted(Path(name).name for name in manifest['models']), expected)
            self.assertTrue(all(Path(name).parent.as_posix()=='models' for name in manifest['models']))
            self.assertEqual(manifest['sha256'],hashlib.sha256(archive.read_bytes()).hexdigest())
            with tarfile.open(archive) as tar:
                members=set(tar.getnames())
            self.assertTrue(set(manifest['models'])<=members)
            self.assertEqual(manifest['files'],len(members))
            # The default edition keeps its own name and ships no models.
            archive,manifest=BUILDER.build(ROOT,'1.2.0',out)
            self.assertEqual(archive.name,'grove-1.2.0.tar.gz')
            self.assertEqual(manifest['models'],[])

    def test_literal_deferred_imports_are_recursively_included(self):
        with TemporaryDirectory() as folder:
            root=Path(folder)
            (root/'dashboard.py').write_text('from deferred_module import DeferredModule\nfirst=DeferredModule("lazy")\nvalue=DeferredModule(dynamic)\n')
            (root/'lazy.py').write_text('import importlib\nsecond=importlib.import_module("nested")\n')
            (root/'nested.py').write_text('import os\n')
            (root/'unused.py').write_text('')
            with patch.object(BUILDER,'ENTRY_POINTS',['dashboard']):
                names={name for _,name in BUILDER.module_closure(root)}
            self.assertEqual(names,{'dashboard.py','lazy.py','nested.py'})

    def test_archive_manifest_and_isolated_runtime(self):
        with TemporaryDirectory() as folder:
            root=Path(folder);out=root/'out';app=root/'app';app.mkdir()
            archive,manifest=BUILDER.build(ROOT,'9.9.9',out)
            self.assertEqual(json.loads((out/'grove-9.9.9.manifest.json').read_text()),manifest)
            self.assertEqual(manifest['sha256'],hashlib.sha256(archive.read_bytes()).hexdigest())
            self.assertEqual(manifest['size'],archive.stat().st_size)
            with tarfile.open(archive) as tar:
                members=tar.getmembers();names={member.name for member in members}
                self.assertEqual(manifest['files'],len(members))
                self.assertEqual(len(names),len(members))
                self.assertTrue(all(member.isfile() and not PurePosixPath(member.name).is_absolute() and '..' not in PurePosixPath(member.name).parts for member in members))
                self.assertEqual(tar.extractfile('VERSION').read(),b'9.9.9\n')
                for name in ('dashboard.html','numerals99.py','planner99.py','index_job_worker.py','analysis_job_worker.py','evaluation_job_worker.py','chat_model_worker.py','countries.json','evaluation.jsonl','example.txt','conversations.jsonl','cluster.example.json'):
                    self.assertIn(name,names)
                self.assertNotIn('settings.json',names)
                self.assertNotIn('chat.html',names)
                tar.extractall(app)
            code='''from pathlib import Path
from tempfile import TemporaryDirectory
import assistant, geo32, numerals99, planner99, reasoning
assert Path(assistant.__file__).resolve().parent == Path.cwd().resolve()
assert geo32.lookup('capital of Japan') == ['Tokyo']
assert reasoning.facts('iso alpha-2 code for Japan') == 'JP'
assert numerals99.answer('convert 42 to roman numerals') == 'XLII'
with TemporaryDirectory() as folder:
    root=Path(folder)
    bot=assistant.Assistant({'models':{},'profiles':{},'packs_db':str(root/'packs.db'),'index':False},root/'db')
    assert bot.ask('hello','s','Local tools','Default')[0] == 'Guide'
    assert 'Tokyo' in bot.ask('capital of Japan','s','Local tools','Default')[1]
    assert bot.ask('/calc 2 + 2','s','Local tools','Default')[1] == '4'
'''
            result=subprocess.run([sys.executable,'-B','-c',code],cwd=app,env=dict(os.environ,PYTHONPATH='',PYTHONDONTWRITEBYTECODE='1',OPENBLAS_NUM_THREADS='1'),capture_output=True,text=True,timeout=30)
            self.assertEqual(result.returncode,0,result.stderr)

    def test_installer_profiles_and_owner_corpus_are_preserved(self):
        packaging=ROOT/'ai-model-deliverables/packaging'
        windows=json.loads((packaging/'windows/settings.template.json').read_text())
        pi=(packaging/'pi/install-pi.sh').read_text()
        match=re.search(r'cat > "\$home/data/settings\.json" <<\'JSON\'\n(.*?)\nJSON',pi,re.S)
        self.assertIsNotNone(match)
        for config in (windows,json.loads(match.group(1))):
            self.assertIn('Default',config['profiles'])
        self.assertIn('[ ! -e "$home/data/conversations.jsonl" ] && [ ! -L "$home/data/conversations.jsonl" ]',pi)
        inno=(packaging/'windows/grove.iss').read_text()
        self.assertIn('Excludes: "cluster.json,conversations.jsonl"',inno)
        self.assertIn('settings_changes.log cluster.json data grove-data',pi)
        self.assertIn('cp -p "$existing" "$home/data/cluster.json"',pi)
        self.assertIn('Source: "{#Staging}\\app\\conversations.jsonl"; DestDir: "{app}\\app"; Flags: onlyifdoesntexist uninsneveruninstall',inno)
        from assistant import ensure_default_profiles
        for config in ({}, {'profiles':{'Custom':'custom'}}, {'profiles':{'Default':'owner','Evidence reader':'owner reader'}}):
            profiles=ensure_default_profiles(config)
            self.assertIn('Default',profiles);self.assertIn('Evidence reader',profiles)
            if 'Custom' in config.get('profiles',{}):self.assertEqual(profiles['Custom'],'custom')
            if config.get('profiles',{}).get('Default')=='owner':self.assertEqual(profiles['Default'],'owner')

    def test_installer_publishing_is_explicit_and_verifies_artifacts(self):
        workflow=(ROOT/'.github/workflows/publish-installers.yml').read_text()
        for token in ('workflow_dispatch:','contents: write','actions: read','gh run download','hashlib.sha256','manifest','--clobber','--draft=false'):
            self.assertIn(token,workflow)
        self.assertIn("data['conclusion']=='success'",workflow)
        self.assertIn("data['headBranch']=='main'",workflow)
        self.assertIn('git merge-base --is-ancestor',workflow)

    @unittest.skipIf(os.name=='nt','POSIX virtualenv symlink fixture')
    def test_smoke_keeps_virtualenv_interpreter_symlink(self):
        spec=importlib.util.spec_from_file_location('release_smoke',ROOT/'ai-model-deliverables/packaging/smoke_release.py')
        smoke=importlib.util.module_from_spec(spec);spec.loader.exec_module(smoke)
        with TemporaryDirectory() as folder:
            link=Path(folder)/'python';link.symlink_to(sys.executable)
            self.assertEqual(smoke.interpreter_path(link),str(link))
            self.assertTrue(Path(smoke.interpreter_path(link)).is_symlink())

    def test_builder_rejects_non_release_versions(self):
        with TemporaryDirectory() as folder:
            with self.assertRaises(SystemExit):BUILDER.build(ROOT,'../bad',folder)

    def test_status_reports_unavailable_load_without_posix_api(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        import dashboard
        with patch.object(dashboard,'bot',SimpleNamespace(engine=None,loaded=False),create=True), \
             patch.object(dashboard,'timings',[],create=True), \
             patch.object(dashboard,'report',return_value={}), \
             patch.object(dashboard.os,'getloadavg',side_effect=AttributeError('Not on Windows'),create=True):
            self.assertIsNone(dashboard.status()['load'])


    def test_installers_provision_shared_research_requirements_and_chromium(self):
        packaging=ROOT/'ai-model-deliverables/packaging'
        windows=(packaging/'windows/build-windows.ps1').read_text()
        pi=(packaging/'pi/install-pi.sh').read_text()
        for installer in (windows,pi):
            self.assertIn('requirements.txt',installer)
            self.assertIn('research_runtime_setup.py',installer)
            self.assertNotIn('$PINS',installer)
        self.assertIn('playwright install chromium',windows)
        self.assertIn('$LASTEXITCODE -ne 0',windows)
        self.assertIn('playwright install --with-deps chromium || fail',pi)
        self.assertLess(pi.index('research_runtime_setup.py'),pi.index('# Make the active link'))
        self.assertIn('PLAYWRIGHT_BROWSERS_PATH=%HERE%browsers',(packaging/'windows/Grove.cmd').read_text())
        self.assertIn('DestDir: "{app}\\browsers"',(packaging/'windows/grove.iss').read_text())


    def test_research_readiness_checks_models_and_browser_and_closes_on_failure(self):
        from unittest.mock import patch
        from research_runtime_setup import main
        with patch('rapidocr.RapidOCR') as ocr,patch('playwright.sync_api.sync_playwright') as driver:
            browser=driver.return_value.__enter__.return_value.chromium.launch.return_value
            browser.new_page.return_value.locator.return_value.inner_text.return_value='Grove browser ready'
            main();ocr.assert_called_once();browser.close.assert_called_once()
            browser.close.reset_mock()
            browser.new_page.side_effect=RuntimeError('broken browser')
            with self.assertRaisesRegex(RuntimeError,'broken browser'):main()
            browser.close.assert_called_once()
