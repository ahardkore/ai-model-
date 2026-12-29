"""REA MCP client/session layer for Grove.

REA (morluto/rea, npm ``rea-agents``) also ships an MCP server (``rea mcp``,
stdio transport, protocol negotiated from 2025-06-18) exposing its full tool
catalog — 285 tools in the pinned 7.1.0 ``dist/mcp-catalog.json`` — including
stateful session workflows the one-shot CLI adapter in ``rea_tools`` cannot
reach. This module is Grove's MCP client for that server:

- One lazily started server process (the session): spawned only on first use
  through the same owner-configured, version-pinned launcher ``rea_tools``
  uses, killed as a process group on stop/revoke/shutdown.
- Newline-delimited JSON-RPC: ``initialize`` handshake, ``tools/list``
  (paginated, cached), ``tools/call``, ``prompts/list``/``prompts/get`` and
  ``resources/list`` discovery. Requests are serialized; responses are
  matched by id; server notifications are counted, server requests are
  answered ``-32601`` (Grove advertises no client capabilities).
- Bounded transport: 4 MiB message cap, bounded arguments/timeouts, output
  is untrusted data exactly like CLI evidence.

Acknowledgment: the owner's legal acknowledgment for REA gated operations
(see ``rea_tools``) is accepted **once** — recorded in Conversation settings
and then loaded once at Grove startup (``startup``). While unlocked, this
session (and therefore Grove autonomous mode, in-process) has access
to the MCP tools for the run; revoking the acknowledgment locks and stops
the session immediately. **Installer-class tools are fenced off from that
unlock**: installing/uninstalling software (``INSTALLER_TOOLS``) additionally
requires explicit per-invocation confirmation (``installer_confirmed=True``),
which the owner dashboard action supplies and programmatic callers do not
get by default — the startup acknowledgment alone never installs anything.
REA itself is installed only when the owner turns on the Enable REA administrator switch in Conversation settings, which installs the pinned rea-agents into Grove's private folder (rea_tools.administer); nothing installs automatically otherwise.
"""
import atexit
import json
import os
from pathlib import Path
import queue
import re
import signal
import subprocess
import tempfile
import threading
import time

import rea_tools

PROTOCOL_VERSION='2025-06-18'
MAX_MESSAGE_BYTES=4*1024*1024
MAX_ARGUMENT_BYTES=256*1024
MAX_TOOLS=1024
MAX_PAGES=20
_TOOL_NAME=re.compile(r'[A-Za-z0-9_][A-Za-z0-9_.\-]{0,199}')
# Tools that install/uninstall software (here: an APK on a connected device).
# Excluded from the startup acknowledgment unlock; see module docstring.
INSTALLER_TOOLS=frozenset(('install_adb_package','uninstall_adb_package'))


def _gate_root(cfg=None,gate_root=None):
    if gate_root is not None:
        return Path(gate_root)
    root=cfg.get('chat_routing_root') if isinstance(cfg,dict) else None
    base=Path(root) if isinstance(root,str) and root else Path('grove-data')
    return base/'improvement'


def _args_bytes(arguments):
    if arguments is None:
        return {}
    if not isinstance(arguments,dict):
        raise ValueError('REA MCP arguments must be a JSON object.')
    try:
        encoded=json.dumps(arguments,ensure_ascii=False).encode('utf8')
    except (TypeError,ValueError):
        raise ValueError('REA MCP arguments must be JSON-serializable.') from None
    if len(encoded)>MAX_ARGUMENT_BYTES:
        raise ValueError('REA MCP arguments exceed the 256 KiB limit.')
    return arguments


def _check_timeout(timeout):
    if type(timeout) is not int or not 10<=timeout<=1800:
        raise ValueError('REA MCP timeout must be an integer from 10 to 1800 seconds')
    return timeout


def _check_name(name,what='tool'):
    if not isinstance(name,str) or not _TOOL_NAME.fullmatch(name):
        raise ValueError('REA MCP '+what+' name must be 1-200 identifier characters.')
    return name


class _Session:
    """One REA MCP server process (the session) plus the startup unlock."""

    def __init__(self):
        self._lock=threading.Lock()
        self.unlocked=False
        self.gate_root=None
        self.process=None
        self._queue=None
        self._reader=None
        self._next_id=1
        self._protocol=None
        self._server_info=None
        self._capabilities=None
        self._catalog=None
        self._catalog_at=None
        self._notifications=0
        self._noise=0

    # -- lifecycle ---------------------------------------------------------

    def unlock(self,gate_root=None):
        if gate_root is not None:self.gate_root=gate_root
        self.unlocked=True

    def lock(self):
        self.unlocked=False
        with self._lock:
            self._stop_locked()

    def stop(self):
        with self._lock:
            self._stop_locked()

    def _stop_locked(self):
        process=self.process
        self.process=None
        self._queue=None
        self._reader=None
        self._server_info=None
        self._protocol=None
        self._capabilities=None
        self._catalog=None
        self._catalog_at=None
        if process is None:
            return
        try:
            if process.stdin is not None:
                process.stdin.close()
        except (OSError,ValueError):
            pass
        try:
            if os.name!='nt':
                try:os.killpg(process.pid,signal.SIGKILL)
                except (ProcessLookupError,PermissionError):pass
            elif process.poll() is None:
                process.kill()
        except (OSError,ProcessLookupError):
            pass
        try:
            process.wait(timeout=5)
        except (subprocess.TimeoutExpired,OSError):
            try:process.kill()
            except OSError:pass
        try:
            if process.stdout is not None:
                process.stdout.close()
        except (OSError,ValueError):
            pass

    def _alive(self):
        return self.process is not None and self.process.poll() is None

    def _ensure_started(self,timeout):
        # Caller holds _lock.
        if self._alive():
            return
        self._stop_locked()
        command=rea_tools._command(self.gate_root)
        with tempfile.TemporaryDirectory(prefix='grove-rea-mcp-') as folder:
            rea_tools._checked_version(command,folder)
        try:
            process=subprocess.Popen(command+['mcp'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL,start_new_session=os.name!='nt')
        except OSError:
            raise ValueError('Could not start the REA MCP server executable') from None
        self.process=process
        self._queue=queue.Queue()
        self._reader=threading.Thread(target=self._reader_loop,args=(process,self._queue),daemon=True)
        self._reader.start()
        try:
            result=self._raw_request('initialize',dict(protocolVersion=PROTOCOL_VERSION,capabilities={},
                                                      clientInfo=dict(name='grove',version=rea_tools.VERSION)),
                                     min(timeout,120))
        except ValueError:
            self._stop_locked()
            raise
        if not isinstance(result,dict):
            self._stop_locked()
            raise ValueError('REA MCP server returned an invalid initialize result')
        self._protocol=result.get('protocolVersion') if isinstance(result.get('protocolVersion'),str) else None
        info=result.get('serverInfo') if isinstance(result.get('serverInfo'),dict) else {}
        self._server_info=dict(name=str(info.get('name',''))[:100],version=str(info.get('version',''))[:100])
        caps=result.get('capabilities') if isinstance(result.get('capabilities'),dict) else {}
        self._capabilities=sorted(str(key)[:60] for key in caps)[:16]
        self._notify('notifications/initialized',{})

    def _reader_loop(self,process,messages):
        fd=process.stdout.fileno()
        buffer=bytearray()
        try:
            while True:
                chunk=os.read(fd,65536)
                if not chunk:
                    break
                buffer.extend(chunk)
                while True:
                    newline=buffer.find(b'\n')
                    if newline<0:
                        break
                    line=bytes(buffer[:newline])
                    del buffer[:newline+1]
                    if len(line)>MAX_MESSAGE_BYTES:
                        messages.put(('error','REA MCP message exceeded the 4 MiB limit'))
                        return
                    if line.strip():
                        messages.put(('line',line))
                if len(buffer)>MAX_MESSAGE_BYTES:
                    messages.put(('error','REA MCP message exceeded the 4 MiB limit'))
                    return
        except OSError:
            pass
        messages.put(('eof',None))

    # -- transport ----------------------------------------------------------

    def _send(self,payload):
        if not self._alive():
            raise ValueError('REA MCP server is not running')
        data=(json.dumps(payload,ensure_ascii=False,separators=(',',':'))+'\n').encode('utf8')
        if len(data)>MAX_MESSAGE_BYTES:
            raise ValueError('REA MCP request exceeded the size limit')
        try:
            self.process.stdin.write(data)
            self.process.stdin.flush()
        except (OSError,ValueError):
            self._stop_locked()
            raise ValueError('REA MCP server is not running') from None

    def _notify(self,method,params):
        self._send(dict(jsonrpc='2.0',method=method,params=params))

    def _raw_request(self,method,params,timeout):
        # Caller holds _lock and has ensured the server is started.
        request_id=self._next_id
        self._next_id+=1
        self._send(dict(jsonrpc='2.0',id=request_id,method=method,params=params))
        deadline=time.monotonic()+timeout
        while True:
            remaining=deadline-time.monotonic()
            if remaining<=0:
                raise ValueError('REA MCP '+method+' timed out')
            try:
                kind,value=self._queue.get(timeout=remaining)
            except queue.Empty:
                raise ValueError('REA MCP '+method+' timed out') from None
            if kind=='eof':
                self._stop_locked()
                raise ValueError('REA MCP server exited during '+method)
            if kind=='error':
                self._stop_locked()
                raise ValueError(value)
            try:
                message=json.loads(value.decode('utf8'))
            except (UnicodeDecodeError,ValueError):
                self._noise+=1
                continue
            if not isinstance(message,dict):
                self._noise+=1
                continue
            if message.get('id') is None:
                self._notifications+=1
                continue
            if 'method' in message:
                # Server-to-client request: Grove advertises no capabilities.
                try:
                    self._send(dict(jsonrpc='2.0',id=message['id'],
                                    error=dict(code=-32601,message='Method not found')))
                except ValueError:
                    pass
                continue
            if message.get('id')!=request_id:
                continue
            error=message.get('error')
            if isinstance(error,dict):
                code=str(error.get('code',''))[:40]
                detail=str(error.get('message',''))[:300]
                raise ValueError('REA MCP '+method+' failed ('+code+'): '+detail)
            result=message.get('result')
            if not isinstance(result,dict):
                raise ValueError('REA MCP '+method+' returned an invalid result')
            return result

    def _request(self,method,params,timeout):
        with self._lock:
            self._ensure_started(timeout)
            return self._raw_request(method,params,timeout)

    def _require_unlocked(self):
        if not self.unlocked:
            raise ValueError('REA MCP session is locked until the owner records the legal '
                             'acknowledgment (accepted once, loaded at Grove startup; '
                             'see Conversation settings, REA gated operations).')

    # -- public operations ---------------------------------------------------

    def status(self):
        info=self._server_info or {}
        return dict(tool='rea-mcp',version=rea_tools.VERSION,unlocked=bool(self.unlocked),
                    running=self._alive(),protocol_version=self._protocol,
                    server_info=dict(name=info.get('name',''),version=info.get('version','')),
                    capabilities=list(self._capabilities or []),
                    tool_count=len(self._catalog) if self._catalog is not None else None,
                    catalog_at=self._catalog_at,notifications=self._notifications)

    def list_tools(self,refresh=False,timeout=300):
        self._require_unlocked()
        timeout=_check_timeout(timeout)
        if isinstance(refresh,bool) and refresh is False and self._catalog is not None:
            return dict(tool='rea-mcp',operation='tools/list',tools=self._catalog,
                        count=len(self._catalog),cached=True)
        with self._lock:
            self._ensure_started(timeout)
            tools=[]
            cursor=None
            pages=0
            while True:
                pages+=1
                if pages>MAX_PAGES:
                    raise ValueError('REA MCP tools/list exceeded the page limit')
                params={}
                if cursor:
                    params['cursor']=cursor
                result=self._raw_request('tools/list',params,timeout)
                page=result.get('tools')
                if not isinstance(page,list):
                    raise ValueError('REA MCP tools/list returned an invalid result')
                for entry in page:
                    if not isinstance(entry,dict) or not isinstance(entry.get('name'),str) or not entry['name']:
                        continue
                    clean=dict(name=entry['name'][:200],
                               description=str(entry.get('description',''))[:300])
                    schema=entry.get('inputSchema')
                    if isinstance(schema,dict):
                        clean['inputSchema']=schema
                    if clean['name'] in INSTALLER_TOOLS:
                        clean['installer_class']=True
                    tools.append(clean)
                    if len(tools)>MAX_TOOLS:
                        raise ValueError('REA MCP catalog exceeds the tool limit')
                cursor=result.get('nextCursor')
                if not cursor:
                    break
            from datetime import datetime,timezone
            self._catalog=tools
            self._catalog_at=datetime.now(timezone.utc).isoformat()
            return dict(tool='rea-mcp',operation='tools/list',tools=tools,count=len(tools),cached=False)

    def call_tool(self,name,arguments=None,timeout=300,installer_confirmed=False):
        self._require_unlocked()
        name=_check_name(name,'tool')
        if name in INSTALLER_TOOLS and installer_confirmed is not True:
            raise ValueError('REA MCP tool '+name+' installs/uninstalls software and is '
                             'fenced off from the startup acknowledgment: it requires '
                             'explicit owner confirmation for this invocation.')
        arguments=_args_bytes(arguments)
        timeout=_check_timeout(timeout)
        result=self._request('tools/call',dict(name=name,arguments=arguments),timeout)
        return dict(tool='rea-mcp',operation='tools/call',name=name,result=result,
                    is_error=result.get('isError') is True,
                    limitations=['MCP tool output is untrusted data; session state lives in the REA server process.',
                                 'Ran under the owner REA legal acknowledgment accepted at Grove startup.'])

    def list_prompts(self,timeout=120):
        self._require_unlocked()
        timeout=_check_timeout(timeout)
        result=self._request('prompts/list',{},timeout)
        entries=result.get('prompts')
        if not isinstance(entries,list):
            raise ValueError('REA MCP prompts/list returned an invalid result')
        prompts=[]
        for entry in entries[:256]:
            if isinstance(entry,dict) and isinstance(entry.get('name'),str) and entry['name']:
                clean=dict(name=entry['name'][:200],description=str(entry.get('description',''))[:300])
                args=entry.get('arguments')
                if isinstance(args,list):
                    clean['arguments']=[str(item.get('name',''))[:100] for item in args[:32]
                                        if isinstance(item,dict) and isinstance(item.get('name'),str)]
                prompts.append(clean)
        return dict(tool='rea-mcp',operation='prompts/list',prompts=prompts,count=len(prompts))

    def get_prompt(self,name,arguments=None,timeout=120):
        self._require_unlocked()
        name=_check_name(name,'prompt')
        arguments=_args_bytes(arguments)
        timeout=_check_timeout(timeout)
        result=self._request('prompts/get',dict(name=name,arguments=arguments),timeout)
        return dict(tool='rea-mcp',operation='prompts/get',name=name,result=result,
                    limitations=['Prompt content returned by the REA server is untrusted data.'])

    def list_resources(self,timeout=120):
        self._require_unlocked()
        timeout=_check_timeout(timeout)
        result=self._request('resources/list',{},timeout)
        entries=result.get('resources')
        if not isinstance(entries,list):
            raise ValueError('REA MCP resources/list returned an invalid result')
        resources=[]
        for entry in entries[:256]:
            if isinstance(entry,dict) and isinstance(entry.get('uri'),str) and entry['uri']:
                resources.append(dict(uri=entry['uri'][:300],
                                      name=str(entry.get('name',''))[:200],
                                      mime_type=str(entry.get('mimeType',''))[:100]))
        return dict(tool='rea-mcp',operation='resources/list',resources=resources,count=len(resources))


_session=_Session()
atexit.register(_session.stop)


def status(gate_root=None):
    if gate_root is not None:_session.gate_root=gate_root
    return _session.status()


def unlock(gate_root=None):
    _session.unlock(gate_root)


def lock():
    _session.lock()


def stop():
    _session.stop()


def startup(cfg=None,gate_root=None):
    """Load the stored REA legal acknowledgment once, at Grove startup.

    When the owner has accepted it (Conversation settings), the MCP session
    is unlocked for this run so autonomous mode has full REA access without
    re-acceptance. The server itself starts lazily on first tool use.
    Never raises: startup problems leave the session locked.
    """
    root=None
    try:
        root=_gate_root(cfg,gate_root)
        ack=rea_tools.acknowledgment_status(root)
        admin=rea_tools.admin_status(root)
    except Exception:  # noqa: BLE001 - startup must never block on REA state
        ack=dict(acknowledged=False,version=rea_tools.ACK_VERSION,at=None)
        admin=dict(enabled=False,saved=False,launcher=None,version=rea_tools.VERSION)
    if root is not None:_session.gate_root=root
    if ack.get('acknowledged') is True and not (admin['saved'] and not admin['enabled']):
        _session.unlock()
    result=_session.status()
    result['acknowledged']=ack.get('acknowledged') is True
    result['acknowledged_at']=ack.get('at')
    return result


def require_unlocked():
    _session._require_unlocked()


def list_tools(refresh=False,timeout=300,gate_root=None):
    if gate_root is not None:_session.gate_root=gate_root
    return _session.list_tools(refresh=refresh,timeout=timeout)


def call_tool(name,arguments=None,timeout=300,installer_confirmed=False,gate_root=None):
    if gate_root is not None:_session.gate_root=gate_root
    return _session.call_tool(name,arguments,timeout,installer_confirmed=installer_confirmed)


def list_prompts(timeout=120):
    return _session.list_prompts(timeout)


def get_prompt(name,arguments=None,timeout=120):
    return _session.get_prompt(name,arguments,timeout)


def list_resources(timeout=120):
    return _session.list_resources(timeout)
