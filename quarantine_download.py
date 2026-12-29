"""Governed quarantine downloads for reverse-engineering targets.

Grove can download installers, samples and data packs **into quarantine**
so the owner (and REA's bounded inspectors) can study them — it never
executes, installs or trusts what lands there:

- Landing requires explicit owner approval for that invocation
  (``approved_by_owner=True``). The dashboard action supplies it because
  the owner invoked it; programmatic/autonomous callers do not get it by
  default, and the REA startup acknowledgment is *not* approval to fetch.
- Transport reuses ``web_access`` SSRF rules (public HTTPS URL, DNS pinned
  to validated global addresses, redirects revalidated, no credentials),
  streamed to disk under a size cap and deadline with incremental SHA-256.
- Files land in ``<root>/.grove-quarantine/`` (dashboard passes the coding
  workspace root) with mode 0600, an append-only ``manifest.jsonl`` audit
  log, and are never executed or installed by Grove. REA static inspectors
  can then analyze them in place.
- Screening honesty: if ClamAV (``clamdscan``/``clamscan``) is installed,
  every file is scanned; an infected verdict moves the file to
  ``rejected/`` and fails the call. Without a scanner the record says
  ``unavailable`` — scanning is reported, never faked. No other content
  classification is claimed: source approval plus quarantine hygiene are
  the controls, and the manifest hash is the identity to verify against.
"""
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from http.client import HTTPSConnection, HTTPException
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

import audit_trail
import politeness
import web_access

MAX_DOWNLOAD_BYTES=512*1024*1024
MIN_DOWNLOAD_BYTES=1024
HARD_MAX_DOWNLOAD_BYTES=2*1024*1024*1024
_CHUNK=256*1024
_REDIRECTS=3


def _safe_name(url):
    path=urlsplit(url).path
    raw=unquote(path.rsplit('/',1)[-1] if path else '')
    name=re.sub(r'[^A-Za-z0-9._-]+','-',raw).strip('.-_')
    if not name or not name.strip('.'):
        return 'download.bin'
    return name[:120].strip('.-_') or 'download.bin'


def _unique_name(directory,name):
    candidate=directory/name
    if not candidate.exists():
        return candidate
    if '.' in name[1:]:
        stem,suffix=name.rsplit('.',1)
        suffix='.'+suffix
    else:
        stem,suffix=name,''
    counter=2
    while True:
        candidate=directory/(stem+'-'+str(counter)+suffix)
        if not candidate.exists():
            return candidate
        counter+=1


def scan_file(path):
    """ClamAV verdict for one file: ('clean'|'infected'|'unavailable', scanner)."""
    scanner=shutil.which('clamdscan') or shutil.which('clamscan')
    if not scanner:
        return 'unavailable',None
    try:
        result=subprocess.run([scanner,'--no-summary',str(path)],
                              capture_output=True,text=True,timeout=900)
    except (OSError,subprocess.SubprocessError):
        return 'unavailable',os.path.basename(scanner)
    if result.returncode==0:
        return 'clean',os.path.basename(scanner)
    if result.returncode==1:
        return 'infected',os.path.basename(scanner)
    return 'unavailable',os.path.basename(scanner)


def _fetch_to_file(url,sink,max_bytes,deadline_seconds):
    """Stream url to sink (binary file), returning (size, sha256, content_type, final_url)."""
    url=web_access.public_url(url)
    deadline=time.monotonic()+deadline_seconds
    digest=hashlib.sha256()
    size=0
    content_type='application/octet-stream'
    for hop in range(_REDIRECTS+1):
        parts=urlsplit(url)
        host=parts.hostname
        addresses=web_access.resolve_public(host)
        politeness.PACER.wait(host)
        connection=HTTPSConnection(host,timeout=30)
        connection._create_connection=lambda address,timeout=30,source_address=None,_a=addresses: socket.create_connection((_a[0],443),timeout=timeout)
        try:
            target=parts.path or '/'
            if parts.query:
                target+='?'+parts.query
            connection.request('GET',target,headers={
                'User-Agent':'Grove-quarantine-download/1.0',
                'Accept':'*/*','Accept-Encoding':'identity'})
            response=connection.getresponse()
            if response.status in (301,302,303,307,308):
                if hop==_REDIRECTS:
                    raise ValueError('Web redirect limit exceeded')
                destination=response.getheader('Location')
                if not destination:
                    raise ValueError('Web redirect omitted its location')
                url=web_access.public_url(urljoin(url,destination))
                continue
            if response.status!=200:
                raise ValueError('Web source returned HTTP '+str(response.status))
            if response.getheader('Content-Encoding','identity').lower() not in ('','identity'):
                raise ValueError('Unsupported compressed web response')
            content_type=str(response.getheader('Content-Type','application/octet-stream'))[:120]
            sock=getattr(connection,'sock',None)
            if sock is not None:
                try:sock.settimeout(60)
                except OSError:pass
            while True:
                if time.monotonic()>deadline:
                    raise ValueError('Download timed out')
                chunk=response.read(_CHUNK)
                if not chunk:
                    break
                size+=len(chunk)
                if size>max_bytes:
                    raise ValueError('Download exceeds the '+str(max_bytes)+' byte limit')
                digest.update(chunk)
                sink.write(chunk)
            return size,digest.hexdigest(),content_type,url
        except ValueError:
            raise
        except (OSError,HTTPException):
            raise ValueError('Download source could not be read') from None
        finally:
            try:connection.close()
            except Exception:pass
    raise ValueError('Download did not complete')


def _append_manifest(root,record):
    path=root/'manifest.jsonl'
    prev=None
    if path.is_file():
        try:
            for line in reversed(path.read_bytes().decode('utf8', 'replace').splitlines()):
                if not line.strip():
                    continue
                try:
                    tail=json.loads(line)
                except ValueError:
                    tail=None
                if isinstance(tail,dict):
                    prev=tail.get('digest') if isinstance(tail.get('digest'),str) else None
                break
        except OSError:
            prev=None
    payload={key:value for key,value in record.items() if key not in ('prev','digest')}
    record.update(audit_trail.chain_fields(prev,payload))
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_APPEND|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'a',encoding='utf8') as handle:
        handle.write(json.dumps(record,ensure_ascii=False)+'\n')
    try:os.chmod(path,0o600)
    except OSError:pass


def download(url,root,*,approved_by_owner=False,max_bytes=MAX_DOWNLOAD_BYTES,
             deadline_seconds=600,scan=True,source='owner-approved'):
    """Download url into the quarantine root. Never executes or installs it.

    Requires approved_by_owner=True (explicit owner approval for this
    invocation). Returns the manifest record; raises ValueError on policy,
    transport, size or scanner-verdict failures (infected files are moved
    to ``rejected/`` and recorded before raising).
    """
    if approved_by_owner is not True:
        raise ValueError('Quarantine downloads require explicit owner approval for this invocation.')
    if type(max_bytes) is not int or not MIN_DOWNLOAD_BYTES<=max_bytes<=HARD_MAX_DOWNLOAD_BYTES:
        raise ValueError('Download size limit must be an integer from 1 KiB to 2 GiB')
    if type(deadline_seconds) is not int or not 10<=deadline_seconds<=3600:
        raise ValueError('Download deadline must be an integer from 10 to 3600 seconds')
    validated=web_access.public_url(url)
    root=Path(root)
    root.mkdir(parents=True,exist_ok=True,mode=0o700)
    try:os.chmod(root,0o700)
    except OSError:pass
    descriptor,partial_name=tempfile.mkstemp(prefix='.partial-',dir=root)
    partial=Path(partial_name)
    started=time.monotonic()
    try:
        with os.fdopen(descriptor,'wb') as sink:
            size,sha256,content_type,final_url=_fetch_to_file(validated,sink,max_bytes,deadline_seconds)
    except BaseException:
        politeness.record_fetch(urlsplit(validated).hostname,False,(time.monotonic()-started)*1000)
        try:partial.unlink()
        except OSError:pass
        raise
    politeness.record_fetch(urlsplit(validated).hostname,True,(time.monotonic()-started)*1000,size)
    final=_unique_name(root,_safe_name(final_url))
    if final.resolve().parent!=root.resolve():
        try:partial.unlink()
        except OSError:pass
        raise ValueError('Download name escapes the quarantine directory')
    os.chmod(partial,0o600)
    partial.rename(final)
    verdict,scanner=scan_file(final) if scan else ('skipped',None)
    record=dict(name=final.name,url=validated,final_url=final_url,size=size,sha256=sha256,
                content_type=content_type,verdict=verdict,scanner=scanner,source=str(source)[:100],
                downloaded_at=datetime.now(timezone.utc).isoformat())
    if verdict=='infected':
        rejected=root/'rejected'
        rejected.mkdir(parents=True,exist_ok=True,mode=0o700)
        try:os.chmod(rejected,0o700)
        except OSError:pass
        moved=_unique_name(rejected,final.name)
        final.rename(moved)
        record['rejected']=True
        record['stored_in']='rejected'
        _append_manifest(root,record)
        raise ValueError('Download flagged infected by '+str(scanner)+' (sha256 '+sha256+
                         '); moved to quarantine/rejected/'+moved.name+' and not kept in quarantine')
    _append_manifest(root,record)
    return record


def list_quarantine(root):
    root=Path(root)
    latest={}
    manifest=root/'manifest.jsonl'
    if manifest.is_file():
        try:
            for line in manifest.read_bytes().decode('utf8', 'replace').splitlines():
                try:
                    entry=json.loads(line)
                except ValueError:
                    continue
                if isinstance(entry,dict) and isinstance(entry.get('name'),str):
                    latest[entry['name']]=entry
        except OSError:
            latest={}
    files=[]
    if root.is_dir():
        for path in sorted(root.iterdir(),key=lambda item:item.name):
            if not path.is_file() or path.name=='manifest.jsonl' or path.name.startswith('.partial-'):
                continue
            known=latest.get(path.name) or {}
            try:
                size=path.stat().st_size
            except OSError:
                continue
            files.append(dict(name=path.name,size=size,
                              sha256=known.get('sha256'),verdict=known.get('verdict','unknown'),
                              downloaded_at=known.get('downloaded_at')))
    return dict(tool='quarantine-download',operation='quarantine/list',files=files,count=len(files))
