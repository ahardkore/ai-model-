"""Encrypted credential vault and lifecycle (foundation audit #100,
tranche 11).

Owner-directed change: credential handling is available under the
safety acknowledgment. This module is a single-file vault:

- Format ``GROVEV1`` = magic, 16-byte salt, 16-byte nonce, 32-byte
  HMAC tag, ciphertext. Keys come from PBKDF2-HMAC-SHA256
  (200k iterations) over the owner passphrase, split into encryption
  and MAC keys by HMAC domain separation; the stream is HMAC-counter
  mode and the tag is encrypt-then-MAC over salt||nonce||ciphertext.
  That is a documented stdlib construction, not a certified cipher
  suite — prefer it over plaintext env files, not over a platform
  keychain for high-value secrets.
- The passphrase is never stored. Wrong passphrases and tampered
  vaults are indistinguishable (tag failure) and reported as such.
- Lifecycle: set (with optional TTL expiry), get, list (metadata only),
  delete, and passphrase rotation. Every operation can append a
  hash-chained audit event naming the credential — never its value or
  the passphrase.
- Vault files are written mode 0600 via temp-file + atomic rename.
"""
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
from datetime import datetime, timedelta, timezone

import audit_trail

_MAGIC = b'GROVEV1\n'
_SALT_LEN = 16
_NONCE_LEN = 16
_TAG_LEN = 32
_PBKDF2_ITERATIONS = 200_000
MAX_PLAINTEXT_BYTES = 256 * 1024
MAX_VAULT_FILE_BYTES = 1024 * 1024
MAX_CREDENTIALS = 200
MAX_VALUE_CHARS = 8192
_NAME = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$')


def _now():
    return datetime.now(timezone.utc)


def _check_passphrase(passphrase):
    if not isinstance(passphrase, str) or not 8 <= len(passphrase) <= 1024:
        raise ValueError('Passphrase must be text of 8 to 1024 characters.')
    return passphrase


def _check_name(name):
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        raise ValueError('Credential name must be 1-64 letters/digits/._- characters.')
    return name


def _derive(passphrase, salt):
    master = hashlib.pbkdf2_hmac('sha256', passphrase.encode('utf-8'), salt,
                                 _PBKDF2_ITERATIONS, dklen=32)
    enc_key = hmac.new(master, b'grove-vault-enc', hashlib.sha256).digest()
    mac_key = hmac.new(master, b'grove-vault-mac', hashlib.sha256).digest()
    return enc_key, mac_key


def _keystream(enc_key, nonce, length):
    out = bytearray()
    counter = 0
    while len(out) < length:
        out += hmac.new(enc_key, nonce + counter.to_bytes(8, 'big'),
                        hashlib.sha256).digest()
        counter += 1
    return bytes(out[:length])


def _xor(data, stream):
    return bytes(left ^ right for left, right in zip(data, stream, strict=False))


def _encrypt(document, passphrase):
    plaintext = json.dumps(document, sort_keys=True).encode('utf-8')
    if len(plaintext) > MAX_PLAINTEXT_BYTES:
        raise ValueError('Vault contents exceed the size limit.')
    salt = secrets.token_bytes(_SALT_LEN)
    nonce = secrets.token_bytes(_NONCE_LEN)
    enc_key, mac_key = _derive(passphrase, salt)
    ciphertext = _xor(plaintext, _keystream(enc_key, nonce, len(plaintext)))
    tag = hmac.new(mac_key, salt + nonce + ciphertext, hashlib.sha256).digest()
    return _MAGIC + salt + nonce + tag + ciphertext


def _decrypt(blob, passphrase):
    header = len(_MAGIC) + _SALT_LEN + _NONCE_LEN + _TAG_LEN
    if len(blob) < header or not blob.startswith(_MAGIC):
        raise ValueError('Not a Grove credential vault.')
    pos = len(_MAGIC)
    salt = blob[pos:pos + _SALT_LEN]; pos += _SALT_LEN
    nonce = blob[pos:pos + _NONCE_LEN]; pos += _NONCE_LEN
    tag = blob[pos:pos + _TAG_LEN]; pos += _TAG_LEN
    ciphertext = blob[pos:]
    enc_key, mac_key = _derive(passphrase, salt)
    expected = hmac.new(mac_key, salt + nonce + ciphertext, hashlib.sha256).digest()
    if not hmac.compare_digest(expected, tag):
        raise ValueError('Incorrect passphrase or corrupt vault.')
    plaintext = _xor(ciphertext, _keystream(enc_key, nonce, len(ciphertext)))
    try:
        document = json.loads(plaintext.decode('utf-8'))
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError('Corrupt vault contents.') from exc
    if not isinstance(document, dict) or not isinstance(document.get('entries'), dict):
        raise ValueError('Corrupt vault contents.')
    return document


def _load(path, passphrase):
    target = Path(path)
    try:
        with target.open('rb') as stream:
            blob = stream.read(MAX_VAULT_FILE_BYTES + 1)
    except FileNotFoundError:
        return dict(entries={})
    if len(blob) > MAX_VAULT_FILE_BYTES:
        raise ValueError('Vault file exceeds the size limit.')
    return _decrypt(blob, passphrase)


def _save(path, document, passphrase):
    blob = _encrypt(document, passphrase)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temp = target.parent / (target.name + '.tmp-' + secrets.token_hex(6))
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(blob)
    os.replace(temp, target)
    try:
        os.chmod(target, 0o600)
    except OSError:
        pass


def _audit(audit_path, event, name):
    if audit_path is not None:
        audit_trail.AuditTrail(audit_path).append(
            dict(event=event, credential=name))


def _expired(entry):
    if not isinstance(entry, dict):
        return True
    expires = entry.get('expires')
    if not expires:
        return False
    try:
        moment = datetime.fromisoformat(str(expires))
    except ValueError:
        return True
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return _now() >= moment


def set_credential(path, name, value, passphrase, *, ttl_days=None, audit_path=None):
    """Store (or replace) one credential; passphrase required every call."""
    _check_name(name)
    _check_passphrase(passphrase)
    if not isinstance(value, str) or len(value) > MAX_VALUE_CHARS:
        raise ValueError('Credential value must be text of at most %d characters.' % MAX_VALUE_CHARS)
    if ttl_days is not None and (isinstance(ttl_days, bool) or not isinstance(ttl_days, int)
                                 or not 0 <= ttl_days <= 3650):
        raise ValueError('ttl_days must be an integer between 0 and 3650.')
    document = _load(path, passphrase)
    entries = document['entries']
    if name not in entries and len(entries) >= MAX_CREDENTIALS:
        raise ValueError('Vault already holds the maximum number of credentials.')
    created = _now()
    expires = created + timedelta(days=ttl_days) if ttl_days is not None else None
    entries[name] = dict(value=value, created=created.isoformat(),
                         expires=expires.isoformat() if expires else None)
    _save(path, document, passphrase)
    _audit(audit_path, 'credential_set', name)
    return dict(name=name, created=entries[name]['created'],
                expires=entries[name]['expires'])


def get_credential(path, name, passphrase, *, audit_path=None):
    """Return one credential value (owner-authenticated callers only)."""
    _check_name(name)
    _check_passphrase(passphrase)
    document = _load(path, passphrase)
    entry = document['entries'].get(name)
    if not isinstance(entry, dict) or not isinstance(entry.get('value'), str):
        raise ValueError('No credential named %s.' % name)
    if _expired(entry):
        raise ValueError('Credential %s has expired; set it again to renew.' % name)
    _audit(audit_path, 'credential_get', name)
    return entry['value']


def list_credentials(path, passphrase):
    """Names + metadata only — values never leave the vault listing."""
    _check_passphrase(passphrase)
    document = _load(path, passphrase)
    return [dict(name=name,
                 created=entry.get('created') if isinstance(entry, dict) else None,
                 expires=entry.get('expires') if isinstance(entry, dict) else None,
                 expired=_expired(entry))
            for name, entry in sorted(document['entries'].items())]


def delete_credential(path, name, passphrase, *, audit_path=None):
    """Remove one credential permanently."""
    _check_name(name)
    _check_passphrase(passphrase)
    document = _load(path, passphrase)
    if name not in document['entries']:
        raise ValueError('No credential named %s.' % name)
    del document['entries'][name]
    _save(path, document, passphrase)
    _audit(audit_path, 'credential_delete', name)
    return dict(deleted=name)


def rotate_passphrase(path, old_passphrase, new_passphrase, *, audit_path=None):
    """Re-encrypt the vault under a new passphrase."""
    _check_passphrase(old_passphrase)
    _check_passphrase(new_passphrase)
    if old_passphrase == new_passphrase:
        raise ValueError('New passphrase must differ from the old one.')
    document = _load(path, old_passphrase)
    _save(path, document, new_passphrase)
    _audit(audit_path, 'credential_rotate', '*')
    return dict(rotated=True, credentials=len(document['entries']))
