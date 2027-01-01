"""Failure-injected installer tests. No downloads, package managers or services."""
import importlib.util
import io
import os
from pathlib import Path
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
SUPPORT=ROOT/'ai-model-deliverables/packaging/windows/install_transaction.py'
spec=importlib.util.spec_from_file_location('install_transaction',SUPPORT)
transaction=importlib.util.module_from_spec(spec);spec.loader.exec_module(transaction)


class Recovery(unittest.TestCase):
    def test_windows_snapshot_restores_runtime_and_owner_data(self):
        with TemporaryDirectory() as folder:
            root=Path(folder);backup=root/'.rollback/test'
            (root/'app').mkdir();(root/'app/owner.db').write_bytes(b'owner-data')
            (root/'python').mkdir();(root/'python/runtime').write_text('old')
            with patch.object(transaction.shutil,'disk_usage',return_value=type('Disk',(),{'free':10*1024**3})()):
                transaction.snapshot(root,backup)
            (root/'app/owner.db').write_bytes(b'changed');(root/'app/new.py').touch()
            (root/'python/runtime').write_text('new');(root/'browsers').mkdir()
            transaction.restore(root,backup)
            self.assertEqual((root/'app/owner.db').read_bytes(),b'owner-data')
            self.assertEqual((root/'python/runtime').read_text(),'old')
            self.assertFalse((root/'app/new.py').exists());self.assertFalse((root/'browsers').exists())
            self.assertTrue((backup/'complete.json').exists())

    def test_windows_partial_snapshot_never_restores(self):
        with TemporaryDirectory() as folder:
            root=Path(folder);(root/'app').mkdir();(root/'app/owner.db').write_text('safe')
            with self.assertRaises(FileNotFoundError):transaction.restore(root,root/'missing')
            self.assertEqual((root/'app/owner.db').read_text(),'safe')

    @unittest.skipIf(os.name=='nt','POSIX symlink updater fixture')
    def test_code_only_updater_cannot_activate_an_unprepared_isolated_runtime(self):
        source=ROOT/'ai-model-deliverables/experiments-ai-model-patch/bench/grove_update.py'
        spec=importlib.util.spec_from_file_location('installer_updater_fixture',source)
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        with TemporaryDirectory() as folder:
            root=Path(folder)
            old=root/'versions/1.0.0';new=root/'versions/1.0.1'
            (old/'.venv').mkdir(parents=True);new.mkdir()
            (old/'VERSION').write_text('1.0.0');(root/'current').symlink_to('versions/1.0.0')
            with self.assertRaisesRegex(module.UpdateError,'per-version runtimes'):
                module.Updater(root,'')._activate('1.0.1')
            self.assertEqual(os.readlink(root/'current'),'versions/1.0.0')

    @unittest.skipIf(os.name=='nt','POSIX symlink updater fixture')
    def test_updater_seeds_bundled_chat_corpus_without_overwriting_owner(self):
        source=ROOT/'ai-model-deliverables/experiments-ai-model-patch/bench/grove_update.py'
        spec=importlib.util.spec_from_file_location('installer_corpus_fixture',source)
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        with TemporaryDirectory() as folder:
            root=Path(folder);updater=module.Updater(root)
            first=updater.versions/'1.0.1';first.mkdir(parents=True)
            (first/'conversations.jsonl').write_text('bundled')
            updater._activate('1.0.1')
            self.assertEqual((updater.data/'conversations.jsonl').read_text(),'bundled')
            (updater.data/'conversations.jsonl').write_text('owner')
            second=updater.versions/'1.0.2';second.mkdir()
            (second/'conversations.jsonl').write_text('new bundled')
            updater._activate('1.0.2')
            self.assertEqual((updater.data/'conversations.jsonl').read_text(),'owner')
            self.assertEqual((second/'conversations.jsonl').read_text(),'owner')

    @unittest.skipIf(os.name=='nt','POSIX symlink updater fixture')
    def test_updater_preserves_and_migrates_owner_inventory(self):
        source=ROOT/'ai-model-deliverables/experiments-ai-model-patch/bench/grove_update.py'
        spec=importlib.util.spec_from_file_location('installer_inventory_fixture',source)
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        with TemporaryDirectory() as folder:
            root=Path(folder);updater=module.Updater(root)
            old=updater.versions/'1.0.0';old.mkdir(parents=True)
            (old/'cluster.json').write_text('owner inventory')
            updater.current.symlink_to(Path('versions')/'1.0.0')
            first=updater.versions/'1.0.1';first.mkdir()
            updater._activate('1.0.1')
            self.assertEqual((updater.data/'cluster.json').read_text(),'owner inventory')
            self.assertTrue((first/'cluster.json').is_symlink())
            (updater.data/'cluster.json').write_text('updated owner inventory')
            second=updater.versions/'1.0.2';second.mkdir()
            (second/'cluster.json').write_text('not a replacement')
            updater._activate('1.0.2')
            self.assertEqual((second/'cluster.json').read_text(),'updated owner inventory')
            self.assertTrue((second/'cluster.json').is_symlink())

    @unittest.skipIf(os.name=='nt','POSIX installer fixture')
    def test_pi_failure_preserves_active_runtime_and_success_switches_atomically(self):
        with TemporaryDirectory() as folder:
            base=Path(folder);home=base/'grove';bin=base/'bin';bin.mkdir()
            old=home/'versions/1.0.0';old.mkdir(parents=True)
            (old/'dashboard.py').write_text('old code');(home/'current').symlink_to('versions/1.0.0')
            legacy=home/'.venv';legacy.mkdir();(legacy/'keep').write_text('old environment')
            data=home/'data';data.mkdir();(data/'settings.json').write_text('{"owner":"preserve"}')
            archive=base/'release.tar.gz'
            with tarfile.open(archive,'w:gz') as tar:
                for name,value in {'VERSION':'1.0.1','dashboard.py':'new code','requirements.txt':'','research_runtime_setup.py':''}.items():
                    raw=value.encode();info=tarfile.TarInfo(name);info.size=len(raw);tar.addfile(info,io.BytesIO(raw))
            fake=bin/'runtime'
            fake.write_text('#!/bin/sh\necho "fixture runtime $*"\n[ "${FAIL_RUNTIME:-0}" = 0 ] || exit 9\nexit 0\n');fake.chmod(0o755)
            python=bin/'python3'
            python.write_text('#!/bin/sh\nif [ "$1" = "-" ]; then cat >/dev/null; exit 0; fi\nif [ "$1" = "-m" ] && [ "$2" = venv ]; then mkdir -p "$3/bin"; cp "$FAKE_RUNTIME" "$3/bin/python"; exit 0; fi\nexec "$REAL_PYTHON" "$@"\n');python.chmod(0o755)
            sudo=bin/'sudo';sudo.write_text('#!/bin/sh\nexit 0\n');sudo.chmod(0o755)
            env=dict(os.environ,PATH=str(bin)+os.pathsep+os.environ['PATH'],REAL_PYTHON=sys.executable,FAKE_RUNTIME=str(fake),FAIL_RUNTIME='1')
            command=['sh',str(ROOT/'ai-model-deliverables/packaging/pi/install-pi.sh'),'--archive',str(archive),'--home',str(home),'--force','--yes','--no-systemd']
            result=subprocess.run(command,env=env,capture_output=True,text=True,timeout=20)
            self.assertNotEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertEqual(os.readlink(home/'current'),'versions/1.0.0')
            self.assertEqual((legacy/'keep').read_text(),'old environment')
            self.assertIn('fixture runtime',next((home/'install-logs').glob('*.log')).read_text())
            env['FAIL_RUNTIME']='0'
            result=subprocess.run(command,env=env,capture_output=True,text=True,timeout=20)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertEqual(os.readlink(home/'current'),'versions/1.0.1')
            self.assertEqual((data/'settings.json').read_text(),'{"owner":"preserve"}')
            self.assertEqual((legacy/'keep').read_text(),'old environment')
            result=subprocess.run(command,env=env,capture_output=True,text=True,timeout=20)
            self.assertNotEqual(result.returncode,0)
            self.assertIn('already active',result.stderr)

    def test_pi_installer_refuses_root_before_downloading_anything(self):
        with TemporaryDirectory() as folder:
            base=Path(folder);bin=base/'bin';bin.mkdir()
            fake_id=bin/'id'
            fake_id.write_text('#!/bin/sh\nif [ "$1" = "-u" ]; then echo 0; else echo root; fi\n')
            fake_id.chmod(0o755)
            env=dict(os.environ,PATH=str(bin)+os.pathsep+os.environ['PATH'])
            command=['sh',str(ROOT/'ai-model-deliverables/packaging/pi/install-pi.sh'),
                     '--archive',str(base/'missing.tar.gz'),'--yes']
            result=subprocess.run(command,env=env,capture_output=True,text=True,timeout=20)
            self.assertNotEqual(result.returncode,0)
            self.assertIn('normal desktop user',result.stderr)
            self.assertNotIn('Installer output',result.stdout)
            self.assertFalse((base/'grove').exists())
