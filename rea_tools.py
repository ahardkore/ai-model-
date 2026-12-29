"""Optional, pinned REA inspection for coding skills. No downloads, and no setup/install execution without explicit per-invocation owner confirmation.

REA (morluto/rea, npm ``rea-agents``) runs as an external local process, not a
sandbox. Pass only artifacts the owner intends to inspect.

Upstream REA 7.1.0 registers 228 CLI commands (200+ MCP tools besides). Grove
wires them in two tiers, both as fixed argv against the owner-configured,
version-pinned launcher — never a shell, never arbitrary host commands:

- **Static operations** (below): stateless inspection — JavaScript/Electron
  analysis, managed/SQLite/Go/Rust inspectors, native one-shot queries through
  an explicitly named provider, evidence import/export/compare, diagnostics.
- **Gated operations** (``GATED_COMMANDS``, ``gated_command``): every remaining
  registered command — runtime captures, ADB/device operations, live
  instrumentation, firmware/environment families, setup/update, and the rest.
  These can execute their targets or modify devices/projects, so they require
  the owner's recorded legal acknowledgment (``acknowledgment_status`` /
  ``acknowledge``) before the dashboard will dispatch them. Installer-class
  commands (``INSTALLER_COMMANDS``) are fenced off from that acknowledgment
  and additionally require explicit per-invocation confirmation, so the
  acknowledgment alone never installs software; the adapter otherwise keeps Grove's pre-existing
  invariants (pinned version checked per call, absolute launcher path,
  process-group kill, bounded output/timeouts).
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
MAX_DIRECTORY_OUTPUT=1024*1024
MAX_VIEW_OUTPUT=256*1024
MAX_GATED_OUTPUT=4*1024*1024
# Gated commands that install/uninstall software on this host (REA's own
# setup/update/uninstall) or on a connected device (ADB packages). Fenced off
# from the stored acknowledgment: gated_command additionally requires
# installer_confirmed=True (explicit per-invocation owner confirmation,
# supplied only by the owner dashboard action).
INSTALLER_COMMANDS=frozenset(('setup','update','uninstall','install-adb-package','uninstall-adb-package'))
PROVIDERS=('hopper','ghidra','ida','kuna','jadx')
OPERATIONS=('status','providers','capabilities','doctor_provider','mcp_doctor',
            'inspect_js','analyze_directory','inspect_view',
            'inspect_managed_artifact','inspect_managed_members','inspect_sqlite_database',
            'inspect_go_binary','inspect_rust_binary','analyze_native','search_native',
            'function_dossier','decompile','xrefs','trace','instructions',
            'evidence_import','evidence_export','compare_evidence','import_reference_source','gated')

# Commands with dedicated static wrappers above the gated tier. Everything else
# registered by rea-agents 7.1.0 is reachable only through gated_command().
STATIC_COMMANDS=frozenset((
    'analyze', 'analyze-javascript-application', 'capabilities', 'compare', 'decompile',
    'doctor', 'evidence-export', 'evidence-import', 'function', 'import-reference-source',
    'inspect-go-binary', 'inspect-managed-artifact', 'inspect-managed-members',
    'inspect-rust-binary', 'inspect-sqlite-database', 'instructions',
    'inspect-analysis-view', 'providers', 'search', 'trace', 'xrefs'))
GATED_COMMANDS=frozenset((
    'address-to-file-offset', 'analyze-web-bundle', 'annotate-native-function', 'audit-release-exposure',
    'build-reconstruction-obligation-ledger', 'capture-adb-screen', 'capture-browser-scenario', 'capture-desktop-application',
    'capture-electron-scenario', 'capture-native-ui-scenario', 'capture-process', 'capture-web-screenshot',
    'collect-adb-bugreport', 'compare-application-versions', 'compare-artifacts', 'compare-javascript-export-shapes',
    'compare-managed-members', 'compare-process-captures', 'compare-source-to-bundle', 'compare-static-and-observed-endpoints',
    'compare-wasm-interfaces', 'compare-web-captures', 'compare-web-screenshots', 'config',
    'cutter-command', 'debug-with-gdb', 'debug-with-rizin', 'decode-android-resources',
    'decode-interface-builder', 'decode-signal-recording', 'decompile-all', 'decompile-jeb-item',
    'define-native-data-types', 'demangle-swift', 'describe-desktop-application-task', 'discover-webmcp-tools',
    'environment-build', 'environment-compare', 'environment-export', 'environment-serve',
    'evaluate-reconstruction-coverage', 'execute-rizin-command', 'export-desktop-application', 'export-web-scripts',
    'extract-artifact', 'extract-firmware', 'extract-uefi-firmware', 'guidance',
    'guided-workflows', 'identify-flutter-build', 'identify-native-toolchain', 'import-managed-reconstruction',
    'inspect', 'inspect-adb-client', 'inspect-adb-device', 'inspect-adb-display',
    'inspect-adb-package', 'inspect-adb-window', 'inspect-android-class', 'inspect-android-jni-bindings',
    'inspect-android-method', 'inspect-android-package', 'inspect-api-contract', 'inspect-apk-signature',
    'inspect-apktool-client', 'inspect-apple-ips', 'inspect-artifact', 'inspect-asset-catalog',
    'inspect-baml', 'inspect-binary-hardening', 'inspect-binary-layout', 'inspect-byte-entropy',
    'inspect-dart-aot', 'inspect-deb-package', 'inspect-desktop-application', 'inspect-desktop-application-state',
    'inspect-devicetree', 'inspect-dwarf-units', 'inspect-electron-fuses', 'inspect-electron-page',
    'inspect-elf-debug-link', 'inspect-elf-dependencies', 'inspect-elf-notes', 'inspect-elf-unwind-ranges',
    'inspect-erlang-beam', 'inspect-esp-nvs', 'inspect-evidence-bundle', 'inspect-evm-interface',
    'inspect-evtx-archive', 'inspect-firmware-architecture-candidates', 'inspect-firmware-mmio', 'inspect-firmware-regions',
    'inspect-firmware-vector-table', 'inspect-gpu-code-objects', 'inspect-il2cpp-metadata', 'inspect-jeb-client',
    'inspect-kernel-build-config', 'inspect-kernel-module', 'inspect-keyed-archive', 'inspect-labview-artifact',
    'inspect-macho', 'inspect-macho-function-starts', 'inspect-managed-native-boundaries', 'inspect-maven-gradle-metadata',
    'inspect-model-artifact', 'inspect-native-api', 'inspect-native-data-type', 'inspect-native-dispatch-metadata',
    'inspect-native-exports', 'inspect-native-initializers', 'inspect-native-instruction', 'inspect-native-load-image',
    'inspect-ntfs-journal', 'inspect-nuget-nupkg', 'inspect-oci-image-layout', 'inspect-packet-capture',
    'inspect-packet-fields', 'inspect-pcap-capture', 'inspect-pcap-client', 'inspect-pe-certificates',
    'inspect-pe-imports', 'inspect-pe-load-config', 'inspect-pe-overlay', 'inspect-pe-resources',
    'inspect-pe-unwind-ranges', 'inspect-playwright-trace', 'inspect-plist', 'inspect-procedure-hardware-instructions',
    'inspect-python-pyc', 'inspect-recorded-crash', 'inspect-signal-decoders', 'inspect-signature',
    'inspect-uefi-firmware', 'inspect-uefi-nvram', 'inspect-uniffi-library', 'inspect-v8-code-cache',
    'inspect-vsix-package', 'inspect-wasm-artifact', 'inspect-web-event-listeners', 'inspect-web-network-capture',
    'inspect-web-page', 'inspect-windows-shortcut', 'inspect-with-objdump', 'inspect-yara-matches',
    'install-adb-package', 'instrument-with-frida', 'inventory-managed-features', 'list-adb-devices',
    'list-adb-directory', 'list-adb-features', 'list-adb-packages', 'list-adb-processes',
    'list-adb-services', 'list-architectures', 'list-browser-targets', 'list-cutter-sessions',
    'list-electron-targets', 'list-frida-devices', 'list-frida-processes', 'list-javascript-runtime-targets',
    'list-jeb-units', 'list-objdump-architectures', 'list-procedures', 'match-native-functions',
    'observe-javascript-runtime', 'observe-native-calls', 'observe-native-ui', 'observe-web-execution',
    'observe-web-session', 'open-jeb-project', 'procedure-references', 'project-android-application-graph',
    'project-apple-application-graph', 'project-harmony-application-graph', 'project-managed-application-graph', 'pull-adb-file',
    'pull-adb-package', 'push-adb-file', 'read-adb-logcat', 'read-adb-setting',
    'read-bytes', 'reconcile-javascript-runtime', 'recover-javascript-sources', 'recover-protobuf-descriptors',
    'resolve-adb-packages', 'resolve-native-call-targets', 'sample-windows-process', 'search-android-classes',
    'search-bytes', 'search-instructions', 'setup', 'start-adb-activity',
    'start-adb-app', 'stop-adb-app', 'trace-android-references', 'trace-application-feature',
    'trace-dylib-resolution', 'trace-javascript-semantics', 'trace-native-ui-action', 'trace-native-values',
    'trace-web-module-imports', 'trace-web-source-location', 'uninstall', 'uninstall-adb-package',
    'update', 'validate-browser-scenario', 'verify-managed-native-boundaries',
))


def _shim_target(path):
    """Resolve an npm .cmd/.bat shim to the Node .mjs/.js it launches.

    Windows npm installs ``rea`` as a .cmd shim beside the real launcher in
    node_modules. Running the shim through cmd.exe would put a shell
    between Grove and the tool (and let %VAR% expansion mangle arguments),
    so the shim text is read and its fixed Node target executed directly,
    keeping the no-shell invariant. Returns the resolved Path, or None.
    """
    try:
        text=Path(path).read_text(errors='ignore')
    except OSError:
        return None
    base=Path(path).parent
    candidates=re.findall(r'"([^"\r\n]+?\.(?:mjs|js))"',text,re.I)
    candidates+=re.findall(r'node(?:\.exe)?\s+"?([^\s"\r\n]+?\.(?:mjs|js))',text,re.I)
    candidates.sort(key=lambda c:('node_modules' not in c.replace('\\','/'),len(c)))
    for candidate in candidates:
        candidate=candidate.replace('%~dp0',str(base)+'\\')
        resolved=Path(candidate.replace('\\','/'))
        if not resolved.is_absolute():resolved=base/resolved
        if resolved.is_file():return resolved
    return None


def availability():
    executable=os.path.expandvars(os.environ.get('GROVE_REA_CLI',''))
    if not executable:return dict(available=False,version=VERSION,detail='REA is optional and never auto-installed. To enable it: run npm i -g rea-agents (per-user; no administrator needed), then set GROVE_REA_CLI in grove-local.cmd beside Grove.cmd to the absolute launcher path — the npm rea.cmd shim or its .mjs target both work — and restart Grove.')
    path=Path(executable)
    if path.suffix.lower() in ('.cmd','.bat'):
        if path.is_absolute() and path.is_file() and _shim_target(path) is not None:
            return dict(available=True,version=VERSION,detail='Configured via npm shim; its Node launcher is resolved and run directly (no shell). Pinned version is checked on use. REA is an external local process, not a sandbox.')
        return dict(available=False,version=VERSION,detail='GROVE_REA_CLI points at a .cmd/.bat shim whose Node launcher could not be found. Point it directly at the rea .mjs/.js file inside your rea-agents install (absolute path), or reinstall rea-agents so the shim resolves.')
    if not path.is_absolute() or not path.is_file():
        return dict(available=False,version=VERSION,detail='Use an absolute executable path, or a rea .mjs/.js launcher with Node.js on PATH. On Windows the npm rea.cmd shim also works.')
    return dict(available=True,version=VERSION,detail='Configured; pinned version is checked on use. REA is an external local process, not a sandbox.')


def _command():
    state=availability()
    if not state['available']:raise ValueError(state['detail'])
    path=Path(os.path.expandvars(os.environ['GROVE_REA_CLI']))
    if path.suffix.lower() in ('.cmd','.bat'):
        resolved=_shim_target(path)
        if resolved is None:raise ValueError(state['detail'])
        path=resolved
    if path.suffix.lower() in ('.mjs','.js'):
        import shutil
        node=shutil.which('node')
        if not node:raise ValueError('REA requires an installed compatible Node.js runtime')
        return [node,str(path)]
    return [str(path)]


def _run(arguments,cwd,timeout,*,label='REA',max_output=MAX_OUTPUT,tolerant=False):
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
                if os.fstat(stdout.fileno()).st_size>max_output or os.fstat(stderr.fileno()).st_size>max_output:
                    raise ValueError(label+' output exceeded '+str(max_output//1024)+' KiB')
                time.sleep(.05)
            stdout.seek(0)
            result=stdout.read(max_output+1)
            if len(result)>max_output:raise ValueError(label+' output exceeded '+str(max_output//1024)+' KiB')
            text=result.decode('utf8')
            if tolerant:return process.returncode,text
            if process.returncode:raise ValueError(label+' operation failed; inspect the installed tool locally')
            return text
        finally:
            if os.name!='nt':
                try:os.killpg(process.pid,signal.SIGKILL)
                except ProcessLookupError:pass
            elif process.poll() is None:
                process.kill()
            process.wait()


def _checked_version(command,folder):
    version=_run(command+['--version'],folder,10).strip()
    if not re.fullmatch(r'(?:rea(?:-agents)?\s+)?'+re.escape(VERSION),version):
        raise ValueError('REA version mismatch; this adapter supports '+VERSION)
    return version


def _evidence(raw):
    try:result=json.loads(raw)
    except ValueError:raise ValueError('REA returned invalid JSON evidence') from None
    if not isinstance(result,dict) or result.get('error'):raise ValueError('REA returned an invalid or failed evidence object')
    return result


def _file_target(path):
    if not isinstance(path,str):raise ValueError('REA operations need an existing absolute file path')
    target=Path(path)
    if not target.is_absolute() or not target.is_file():
        raise ValueError('REA operations need an existing absolute file path')
    return target


def _dir_target(path):
    if not isinstance(path,str):raise ValueError('REA operations need an existing absolute directory path')
    target=Path(path)
    if not target.is_absolute() or not target.is_dir():
        raise ValueError('REA operations need an existing absolute directory path')
    return target


def _provider(value):
    _text_arg(value,'provider',100)
    if any(char.isspace() for char in value):
        raise ValueError('REA provider must be a single token')
    return value


def _text_arg(value,what,maximum=200):
    if (not isinstance(value,str) or not value.strip() or len(value)>maximum or value.startswith('-')
            or any(not char.isprintable() for char in value)):
        raise ValueError('REA '+what+' must be bounded printable text without a leading dash')
    return value


def _run_op(arguments,*,operation,timeout=120,max_output=MAX_DIRECTORY_OUTPUT,target_name=None,limitations=()):
    command=_command()
    with tempfile.TemporaryDirectory(prefix='grove-rea-') as folder:
        _checked_version(command,folder)
        raw=_run(command+list(arguments)+['--json'],folder,timeout,max_output=max_output)
        result=_evidence(raw)
        public=dict(tool='rea',version=VERSION,operation=operation)
        if target_name is not None:public['target_name']=target_name
        public['evidence']=result
        public['limitations']=list(limitations)+['Static inspection only; this adapter does not execute the target.',
                                                  'Not a functional test or security certification.']
        return public


def _providers_from(report):
    native=report.get('native_analysis') if isinstance(report,dict) else None
    listed=native.get('available_providers') if isinstance(native,dict) else None
    if isinstance(listed,list):
        return [item[:60] for item in listed if isinstance(item,str) and item][:16]
    return []


# ---------------------------------------------------------------------------
# Legal acknowledgment gate for gated operations
# ---------------------------------------------------------------------------

ACK_VERSION='rea-legal-acknowledgment-v1'
ACK_TEXT=('I understand that reverse-engineering software may be restricted by law, '
          'contract (EULA/ToS), or anti-circumvention rules (for example DMCA Section 1201), '
          'and that some REA operations execute target programs or modify connected devices '
          'and projects. I confirm I have the right to inspect the targets I select, I accept '
          'responsibility for how I use these tools, and I understand Grove accepts no liability '
          'for that use.')


def _ack_path(gate_root):
    return Path(gate_root)/'rea-acknowledgment.json'


def acknowledgment_status(gate_root):
    try:
        data=json.loads(_ack_path(gate_root).read_text())
    except (OSError,ValueError,TypeError):
        return dict(acknowledged=False,version=ACK_VERSION,at=None)
    if not isinstance(data,dict) or data.get('acknowledged') is not True or data.get('version')!=ACK_VERSION:
        return dict(acknowledged=False,version=ACK_VERSION,at=None)
    return dict(acknowledged=True,version=ACK_VERSION,
                at=data.get('at') if isinstance(data.get('at'),str) else None)


def acknowledge(gate_root):
    """Record the owner's legal acknowledgment for gated REA operations."""
    from datetime import datetime,timezone
    from cluster_setup import private_json
    path=_ack_path(gate_root)
    try:
        path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    except OSError:
        pass
    private_json(path,dict(version=ACK_VERSION,acknowledged=True,
                           at=datetime.now(timezone.utc).isoformat()))
    return acknowledgment_status(gate_root)


def revoke_acknowledgment(gate_root):
    try:
        _ack_path(gate_root).unlink()
    except OSError:
        pass
    return acknowledgment_status(gate_root)


def require_acknowledged(gate_root):
    if not acknowledgment_status(gate_root)['acknowledged']:
        raise ValueError('REA gated operations are locked until the owner records the legal '
                         'acknowledgment in Conversation settings (REA gated operations).')


def gated_command(name,args=(),*,acknowledged=False,installer_confirmed=False,timeout=300):
    """Run one remaining REA 7.1.0 command under the legal-acknowledgment gate.

    The acknowledgment gates gated operations: callers pass
    ``acknowledged=True`` only after ``require_acknowledged`` succeeds for the
    owner's data root. Installer-class commands additionally require
    ``installer_confirmed=True`` (explicit per-invocation owner confirmation;
    the dashboard action supplies it, programmatic callers do not get it by
    default). Arguments are transported as a bounded argv list (no
    shell); ``--json`` is appended when the caller did not supply it.
    """
    if not isinstance(name,str) or name not in GATED_COMMANDS:
        raise ValueError('Not a gated REA command: '+str(name)[:100])
    if not acknowledged:
        raise ValueError('REA gated operations require the owner legal acknowledgment '
                         'recorded in Conversation settings (REA gated operations).')
    if name in INSTALLER_COMMANDS and installer_confirmed is not True:
        raise ValueError('REA command '+name+' installs/uninstalls software and requires '
                         'explicit owner confirmation for this invocation, beyond the '
                         'stored legal acknowledgment.')
    if (isinstance(args,(str,bytes)) or not isinstance(args,(list,tuple)) or len(args)>64
            or not all(isinstance(item,str) and len(item)<=1000 and '\x00' not in item for item in args)):
        raise ValueError('REA gated arguments must be a list of at most 64 short strings')
    if type(timeout) is not int or not 10<=timeout<=1800:
        raise ValueError('REA gated timeout must be an integer from 10 to 1800 seconds')
    argv=[name]+list(args)
    if '--json' not in argv:
        argv.append('--json')
    command=_command()
    with tempfile.TemporaryDirectory(prefix='grove-rea-') as folder:
        _checked_version(command,folder)
        raw=_run(command+argv,folder,timeout,max_output=MAX_GATED_OUTPUT)
    try:
        evidence=_evidence(raw)
    except ValueError:
        evidence=dict(text=raw[:65536],truncated=len(raw)>65536)
    return dict(tool='rea',version=VERSION,operation='gated:'+name,gated=True,evidence=evidence,
                limitations=['Ran under the owner REA legal acknowledgment; verify target rights and REA evidence limits.',
                             'Some gated operations execute their target or modify devices/projects; output is untrusted data.'])


# ---------------------------------------------------------------------------
# Diagnostics
# ---------------------------------------------------------------------------

def status():
    """Bounded health report: configured, version-checked, doctor outcome, providers."""
    try:
        command=_command()
    except ValueError as error:
        return dict(tool='rea',available=False,version=VERSION,version_ok=False,healthy=False,providers=[],detail=str(error))
    healthy=False
    providers=[]
    with tempfile.TemporaryDirectory(prefix='grove-rea-') as folder:
        try:
            _checked_version(command,folder)
        except ValueError:
            return dict(tool='rea',available=False,version=VERSION,version_ok=False,healthy=False,providers=[],
                        detail='REA version mismatch; this adapter supports '+VERSION)
        try:
            code,raw=_run(command+['doctor','--json'],folder,60,tolerant=True)
        except ValueError:
            code,raw=None,''
        healthy=code==0
        try:report=json.loads(raw) if isinstance(raw,str) else None
        except ValueError:report=None
        if isinstance(report,dict):providers=_providers_from(report)
    return dict(tool='rea',available=True,version=VERSION,version_ok=True,healthy=healthy,providers=providers,
                detail=('Configured; doctor checks passed.' if healthy else
                        'Configured and version-checked; doctor reported unavailable optional checks or providers. '
                        'REA is an external local process, not a sandbox.'))


def providers():
    """List REA analysis providers REA itself reports; selection stays explicit."""
    command=_command()
    with tempfile.TemporaryDirectory(prefix='grove-rea-') as folder:
        _checked_version(command,folder)
        raw=_run(command+['providers','--json'],folder,60)
        try:result=json.loads(raw)
        except ValueError:raise ValueError('REA returned invalid JSON provider information') from None
        entries=result if isinstance(result,list) else result.get('providers') if isinstance(result,dict) else None
        names=[]
        if isinstance(entries,list):
            for entry in entries:
                if isinstance(entry,str) and entry:
                    names.append(entry[:60])
                elif isinstance(entry,dict):
                    for key in ('id','name','provider','provider_id'):
                        if isinstance(entry.get(key),str) and entry[key]:
                            names.append(entry[key][:60])
                            break
        return dict(tool='rea',version=VERSION,operation='providers',providers=names[:32],
                    limitations=['Provider availability is advisory; run status before native analysis and select an explicit provider.'])


def capabilities():
    """Report the provider/auxiliary capabilities REA itself advertises."""
    command=_command()
    with tempfile.TemporaryDirectory(prefix='grove-rea-') as folder:
        _checked_version(command,folder)
        raw=_run(command+['capabilities','--json'],folder,60,max_output=MAX_VIEW_OUTPUT)
        try:result=json.loads(raw)
        except ValueError:raise ValueError('REA returned invalid JSON capability information') from None
        if isinstance(result,dict):
            summary=dict(keys=sorted(str(key)[:60] for key in result)[:32])
            for key in ('providers','capabilities','operations'):
                if isinstance(result.get(key),list):
                    summary[key]=[str(item)[:120] for item in result[key][:32]]
        elif isinstance(result,list):
            summary=dict(items=[json.dumps(item,ensure_ascii=False)[:200] if not isinstance(item,str) else item[:200]
                                for item in result[:32]])
        else:
            summary=dict(keys=[])
        return dict(tool='rea',version=VERSION,operation='capabilities',capabilities=summary,
                    limitations=['Capability advertisement is advisory; run doctor/status before relying on a provider.'])


def doctor_provider(provider):
    """Run REA doctor scoped to one configured native provider engine."""
    provider=_provider(provider)
    command=_command()
    with tempfile.TemporaryDirectory(prefix='grove-rea-') as folder:
        _checked_version(command,folder)
        try:
            code,raw=_run(command+['doctor','--provider',provider,'--json'],folder,60,tolerant=True)
        except ValueError:
            code,raw=None,''
        try:report=json.loads(raw) if isinstance(raw,str) else None
        except ValueError:report=None
        return dict(tool='rea',version=VERSION,operation='doctor',provider=provider,healthy=code==0,
                    providers=_providers_from(report) if isinstance(report,dict) else [],
                    detail=('Provider doctor passed.' if code==0 else
                            'Provider doctor reported problems or could not run; configure the engine outside Grove.' if code is not None else
                            'Provider doctor could not complete.'))


def mcp_doctor():
    """Check production MCP startup the way REA's own doctor does."""
    command=_command()
    with tempfile.TemporaryDirectory(prefix='grove-rea-') as folder:
        _checked_version(command,folder)
        try:
            code,raw=_run(command+['mcp','doctor','--json'],folder,60,tolerant=True)
        except ValueError:
            code,raw=None,''
        keys=[]
        try:report=json.loads(raw) if isinstance(raw,str) else None
        except ValueError:report=None
        if isinstance(report,dict):keys=sorted(str(key)[:60] for key in report)[:32]
        return dict(tool='rea',version=VERSION,operation='mcp_doctor',healthy=code==0,report_keys=keys,
                    detail='See the installed REA logs locally for child diagnostics.')


# ---------------------------------------------------------------------------
# Static inspection operations
# ---------------------------------------------------------------------------

def inspect_javascript(content,name='application.js'):
    if not isinstance(name,str) or Path(name).suffix.lower() not in ('.js','.mjs','.cjs'):raise ValueError('REA adapter accepts JavaScript files only')
    if not isinstance(content,str) or len(content.encode('utf8'))>128*1024:raise ValueError('REA input must be at most 128 KiB of JavaScript')
    command=_command()
    with tempfile.TemporaryDirectory(prefix='grove-rea-') as folder:
        _checked_version(command,folder)
        application=Path(folder)/'application'
        application.mkdir()
        path=application/('application'+Path(name).suffix.lower())
        path.write_text(content,encoding='utf8')
        (application/'package.json').write_text(json.dumps(dict(name='grove-inspection-input',version='0.0.0',
            type='commonjs' if path.suffix=='.cjs' else 'module',main=path.name)),encoding='utf8')
        raw=_run(command+['analyze-javascript-application',str(application),'--json'],folder,60)
        result=_evidence(raw)
        return dict(tool='rea',version=VERSION,operation='analyze-javascript-application',evidence=result,
                    limitations=['Static inspection of the selected file in a temporary application wrapper; project dependencies and other files are not inspected.','Not a functional test or security certification.'])


def analyze_directory(path):
    """Generic REA analysis of an extracted application directory (static)."""
    target=_dir_target(path)
    return _run_op(['analyze',str(target)],operation='analyze',timeout=180,target_name=target.name,
                   limitations=['Project a summary or module page with inspect_view instead of loading whole evidence bundles.'])


def inspect_view(evidence,view):
    """Project a bounded summary/module-page view from a saved evidence object."""
    if not isinstance(evidence,dict):raise ValueError('REA view projection needs an evidence object')
    if len(json.dumps(evidence,ensure_ascii=False).encode('utf8'))>MAX_DIRECTORY_OUTPUT:
        raise ValueError('REA evidence exceeds the 1 MiB view-projection limit')
    if not isinstance(view,dict):raise ValueError('REA view must be an object')
    kind=view.get('kind')
    if kind=='summary':
        clean=dict(kind='summary')
    elif kind=='page':
        collection=view.get('collection','modules')
        offset=view.get('offset',0)
        limit=view.get('limit',32)
        if collection!='modules' or type(offset) is not int or not 0<=offset<=100000 or type(limit) is not int or not 1<=limit<=64:
            raise ValueError('REA page views support the modules collection with bounded offset and limit')
        clean=dict(kind='page',collection=collection,offset=offset,limit=limit)
    else:
        raise ValueError('REA views support summary and bounded module pages only')
    command=_command()
    with tempfile.TemporaryDirectory(prefix='grove-rea-') as folder:
        _checked_version(command,folder)
        request=Path(folder)/'view-request.json'
        request.write_text(json.dumps(dict(source=dict(kind='inline',evidence=evidence),view=clean)),encoding='utf8')
        raw=_run(command+['inspect-analysis-view',str(request),'--json'],folder,60,max_output=MAX_VIEW_OUTPUT)
        result=_evidence(raw)
        return dict(tool='rea',version=VERSION,operation='inspect-analysis-view',view=clean,evidence=result,
                    limitations=['Projection of previously returned evidence; it does not re-inspect the target.',
                                 'Evidence limitations and confidence from the original analysis still apply.'])


def inspect_managed_artifact(path):
    """Inspect a .NET assembly's identity/deployment form without executing it."""
    target=_file_target(path)
    return _run_op(['inspect-managed-artifact',str(target)],operation='inspect-managed-artifact',target_name=target.name)


def inspect_managed_members(path,types=()):
    """Inspect .NET members, optionally narrowed to selected declaring types."""
    target=_file_target(path)
    if isinstance(types,(str,bytes)) or not isinstance(types,(list,tuple)) or len(types)>16:
        raise ValueError('REA member inspection accepts up to sixteen type names')
    arguments=['inspect-managed-members',str(target)]
    for name in types:
        arguments+=['--type',_text_arg(name,'type name')]
    return _run_op(arguments,operation='inspect-managed-members',target_name=target.name,
                   limitations=['Member references remain an assembly-wide inventory; output can be large even when narrowed.'])


def inspect_sqlite_database(path,table=None,row_limit=None):
    """Inspect a SQLite snapshot, optionally sampling one ordinary table."""
    target=_file_target(path)
    arguments=['inspect-sqlite-database',str(target)]
    if table is not None:
        arguments+=['--table',_text_arg(table,'table name')]
    if row_limit is not None:
        if type(row_limit) is not int or not 1<=row_limit<=1000000:
            raise ValueError('REA row limits must be positive integers')
        arguments+=['--row-limit',str(row_limit)]
    return _run_op(arguments,operation='inspect-sqlite-database',target_name=target.name)


def inspect_go_binary(path):
    """Read embedded Go build metadata without a disassembler provider."""
    target=_file_target(path)
    return _run_op(['inspect-go-binary',str(target)],operation='inspect-go-binary',target_name=target.name)


def inspect_rust_binary(path):
    """Read embedded cargo-auditable Rust dependency metadata."""
    target=_file_target(path)
    return _run_op(['inspect-rust-binary',str(target)],operation='inspect-rust-binary',target_name=target.name)


def _native(arguments,operation,target,timeout=180):
    return _run_op(arguments,operation=operation,timeout=timeout,target_name=Path(target).name,
                   limitations=['Requires the selected provider configured outside Grove; run doctor_provider first.'])


def analyze_native(path,provider):
    """One-shot native overview through an explicitly selected provider."""
    target=_file_target(path)
    return _native(['analyze',str(target),'--provider',_provider(provider)],'analyze',target,timeout=300)


def search_native(path,query,provider):
    """Search strings/names in a native target through one provider query."""
    target=_file_target(path)
    return _native(['search',str(target),_text_arg(query,'search text'),'--provider',_provider(provider)],
                   'search',target)


def function_dossier(path,target_name,provider):
    """Return one function dossier by name or address through a provider."""
    target=_file_target(path)
    return _native(['function',str(target),_text_arg(target_name,'function target'),'--provider',_provider(provider)],
                   'function',target)


def decompile(path,address,provider):
    """Decompile one function address to pseudocode through a provider."""
    target=_file_target(path)
    return _native(['decompile',str(target),_text_arg(address,'address'),'--provider',_provider(provider)],'decompile',target)


def xrefs(path,address,provider):
    """List cross-references to one address through a provider."""
    target=_file_target(path)
    return _native(['xrefs',str(target),_text_arg(address,'address'),'--provider',_provider(provider)],'xrefs',target)


def trace(path,query,provider):
    """Trace a search term through a native target with one provider query."""
    target=_file_target(path)
    return _native(['trace',str(target),_text_arg(query,'trace text'),'--provider',_provider(provider)],'trace',target)


def instructions(path,address,provider):
    """Return assembly instructions at one address through a provider."""
    target=_file_target(path)
    return _native(['instructions',str(target),_text_arg(address,'address'),'--provider',_provider(provider)],'instructions',target)


def evidence_import(path):
    """Validate an existing REA evidence bundle through REA itself."""
    target=_file_target(path)
    return _run_op(['evidence-import',str(target)],operation='evidence-import',timeout=120,
                   max_output=MAX_VIEW_OUTPUT,target_name=target.name)


def evidence_export(source,destination):
    """Export canonical evidence JSON; REA preserves an existing destination."""
    origin=_file_target(source)
    if not isinstance(destination,str):raise ValueError('REA evidence export needs an absolute destination path')
    target=Path(destination)
    if not target.is_absolute() or not target.parent.is_dir():
        raise ValueError('REA evidence export destination must be in an existing directory')
    result=_run_op(['evidence-export',str(origin),str(target)],operation='evidence-export',timeout=120,
                   max_output=MAX_VIEW_OUTPUT,target_name=origin.name)
    result['destination_name']=target.name
    result['destination_bytes']=target.stat().st_size if target.is_file() else None
    return result


def compare_evidence(left,right):
    """Compare two saved REA evidence bundles through REA itself."""
    first=_file_target(left)
    second=_file_target(right)
    return _run_op(['compare',str(first),str(second)],operation='compare',timeout=120,
                   max_output=MAX_VIEW_OUTPUT,target_name=first.name,
                   limitations=['Comparison covers the supplied bundles only; the original targets are not re-inspected.'])


def import_reference_source(path,detail='summary',outline_depth=2):
    """Import a historical source tree inventory (summary by default)."""
    target=_dir_target(path)
    if detail not in ('summary','full'):
        raise ValueError('REA reference import detail must be summary or full')
    if type(outline_depth) is not int or not 0<=outline_depth<=100:
        raise ValueError('REA outline depth must be a nonnegative integer')
    arguments=['import-reference-source',str(target),'--detail',detail]
    if detail=='summary':
        arguments+=['--outline-depth',str(outline_depth)]
    return _run_op(arguments,operation='import-reference-source',timeout=180,target_name=target.name,
                   limitations=['Full detail can be very large for large trees; summary is the bounded presentation view.',
                                'The summary is not a graph accepted by source-to-bundle comparison.'])
