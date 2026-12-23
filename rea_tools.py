"""Optional, pinned REA JavaScript inspection. No downloads or setup execution.

REA runs as an external local process, not a sandbox. Pass only artifacts the
owner intends to inspect. This adapter does not expose arbitrary REA commands,
process attachment, browser capture, or native-binary operations.
"""
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import tempfile

VERSION='7.1.0'
MAX_OUTPUT=65536


def availability():
    executable=os.environ.get('GROVE_REA_CLI','')
    if not executable:return dict(available=False,version=VERSION,detail='REA is optional. Set GROVE_REA_CLI to the absolute path of an installed rea launcher. No automatic installation.')
    path=Path(executable)
    if not path.is_absolute() or not path.is_file() or path.suffix.lower() in ('.cmd','.bat'):
        return dict(available=False,version=VERSION,detail='Use an absolute executable path, or a rea .mjs/.js launcher with Node.js on PATH.')
    return dict(available=True,version=VERSION,detail='Configured; pinned version is checked on use. REA is an external local process, not a sandbox.')


def _command():
    state=availability()
    if not state['available']:raise ValueError(state['detail'])
    path=os.environ['GROVE_REA_CLI']
    if Path(path).suffix.lower() in ('.mjs','.js'):
        import shutil
        node=shutil.which('node')
        if not node:raise ValueError('REA requires an installed compatible Node.js runtime')
        return [node,path]
    return [path]


def _run(arguments,cwd,timeout,*,label='REA'):
    with tempfile.TemporaryFile() as stdout,tempfile.TemporaryFile() as stderr:
        try:
            process=subprocess.Popen(arguments,cwd=cwd,stdin=subprocess.DEVNULL,stdout=stdout,stderr=stderr,
                                     start_new_session=os.name!='nt')
        except OSError:raise ValueError('Could not start '+label+' executable') from None
        import time
        deadline=time.monotonic()+timeout
        try:
            while process.poll() is None:
                if time.monotonic()>=deadline:raise ValueError(label+' operation timed out')
                if os.fstat(stdout.fileno()).st_size>MAX_OUTPUT or os.fstat(stderr.fileno()).st_size>MAX_OUTPUT:
                    raise ValueError(label+' output exceeded 64 KiB')
                time.sleep(.05)
            if process.returncode:raise ValueError(label+' operation failed; inspect the installed tool locally')
            stdout.seek(0)
            result=stdout.read(MAX_OUTPUT+1)
            if len(result)>MAX_OUTPUT:raise ValueError(label+' output exceeded 64 KiB')
            return result.decode('utf8')
        finally:
            if os.name!='nt':
                try:os.killpg(process.pid,signal.SIGKILL)
                except ProcessLookupError:pass
            elif process.poll() is None:
                process.kill()
            process.wait()


def inspect_javascript(content,name='application.js'):
    if not isinstance(name,str) or Path(name).suffix.lower() not in ('.js','.mjs','.cjs'):raise ValueError('REA adapter accepts JavaScript files only')
    if not isinstance(content,str) or len(content.encode('utf8'))>128*1024:raise ValueError('REA input must be at most 128 KiB of JavaScript')
    command=_command()
    with tempfile.TemporaryDirectory(prefix='grove-rea-') as folder:
        version=_run(command+['--version'],folder,10).strip()
        if not re.fullmatch(r'(?:rea(?:-agents)?\s+)?'+re.escape(VERSION),version):
            raise ValueError('REA version mismatch; this adapter supports '+VERSION)
        application=Path(folder)/'application'
        application.mkdir()
        path=application/('application'+Path(name).suffix.lower())
        path.write_text(content,encoding='utf8')
        (application/'package.json').write_text(json.dumps(dict(name='grove-inspection-input',version='0.0.0',
            type='commonjs' if path.suffix=='.cjs' else 'module',main=path.name)),encoding='utf8')
        raw=_run(command+['analyze-javascript-application',str(application),'--json'],folder,60)
        try:result=json.loads(raw)
        except ValueError:raise ValueError('REA returned invalid JSON evidence') from None
        if not isinstance(result,dict) or result.get('error'):raise ValueError('REA returned an invalid or failed evidence object')
        return dict(tool='rea',version=VERSION,operation='analyze-javascript-application',evidence=result,
                    limitations=['Static inspection of the selected file in a temporary application wrapper; project dependencies and other files are not inspected.','Not a functional test or security certification.'])
