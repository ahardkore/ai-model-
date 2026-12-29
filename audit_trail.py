"""Tamper-evident append-only audit trail (hash-chained JSONL).

Grove keeps many ledgers (improvement reports, quarantine manifests, job
records); none could prove an entry hadn't been edited after the fact.
This module adds the missing provenance primitive: every appended record
carries ``prev`` (the previous record's digest) and ``digest`` (SHA-256
over the canonical record + prev), so any later edit, deletion or
reordering breaks verification. ``quarantine_download`` chains its
manifest through here; other ledgers can adopt it incrementally.

This proves integrity against casual tampering and bit-rot. It is not a
signature scheme: anyone who can rewrite the whole file and recompute
the chain can forge it — treat a verified chain as evidence, and anchor
digests elsewhere (e.g. reports) when stronger proof matters.
"""
import hashlib
import json
from pathlib import Path


def _canonical(payload):
    try:
        return json.dumps(payload,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode('utf8')
    except RecursionError as exc:
        raise ValueError('Audit payload is nested too deeply.') from exc
    except TypeError as exc:
        raise ValueError('Audit payload is not a JSON object with string keys.') from exc


def digest_for(prev,payload):
    return hashlib.sha256(((prev or '')+'\n').encode('utf8')+_canonical(payload)).hexdigest()


def chain_fields(prev,payload):
    return dict(prev=prev,digest=digest_for(prev,payload))


def verify_records(records):
    prev=None
    for record in records:
        if not isinstance(record,dict) or record.get('prev')!=prev:
            return False
        payload={key:value for key,value in record.items() if key not in ('prev','digest')}
        try:
            expected=digest_for(prev,payload)
        except ValueError:
            return False
        if record.get('digest')!=expected:
            return False
        prev=record['digest']
    return True


class AuditTrail:
    def __init__(self,path):
        self.path=Path(path)

    def _tail_digest(self):
        if not self.path.is_file():
            return None
        try:
            lines=self.path.read_bytes().decode('utf8', 'replace').splitlines()
        except OSError:
            return None
        for line in reversed(lines):
            if not line.strip():
                continue
            try:
                record=json.loads(line)
            except (ValueError, RecursionError):
                continue
            if isinstance(record,dict):
                digest=record.get('digest')
                return digest if isinstance(digest,str) else None
        return None

    def append(self,record):
        if not isinstance(record,dict):
            raise ValueError('Audit records must be JSON objects.')
        stored=dict(record)
        stored.update(chain_fields(self._tail_digest(),record))
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with open(self.path,'a',encoding='utf8') as handle:
            handle.write(json.dumps(stored,ensure_ascii=False)+'\n')
        return stored

    def records(self):
        if not self.path.is_file():
            return []
        parsed=[]
        for line in self.path.read_bytes().decode('utf8', 'replace').splitlines():
            if not line.strip():
                continue
            try:
                record=json.loads(line)
            except (ValueError, RecursionError):
                continue
            if isinstance(record,dict):
                parsed.append(record)
        return parsed

    def verify(self):
        if not self.path.is_file():
            return True
        records=[]
        for line in self.path.read_bytes().decode('utf8', 'replace').splitlines():
            if not line.strip():
                continue
            try:
                records.append(json.loads(line))
            except (ValueError, RecursionError):
                return False
        return verify_records(records)
