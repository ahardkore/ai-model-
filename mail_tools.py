"""SMTP/IMAP mail tools backed by the credential vault (foundation
audit #93, tranche 11).

Email was policy-gated by credentials; with the vault (``credentials``)
in the gated tier it becomes available under the same acknowledgment:
the caller presents a vault credential name + passphrase, the password
is fetched in-process, used for exactly one TLS connection, and never
logged or returned. Hosted-network rule applies — mail hosts must be
bare hostnames resolving only to public addresses. Sending requires
STARTTLS upgrade before login; listing uses IMAP over SSL and returns
headers only (From/Subject/Date), capped. Grove stores no mail and
keeps no mailbox state.
"""
import email
import email.policy
from email.message import EmailMessage
import imaplib
import re
import smtplib

from web_access import resolve_public

MAX_RECIPIENTS = 10
MAX_SUBJECT_CHARS = 200
MAX_BODY_CHARS = 64 * 1024
MAX_HEADER_CHARS = 200
_ADDRESS = re.compile(r'^[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+$')
_MAILBOX = re.compile(r'^[\w .%-]{1,100}$')


def _validate_host(host):
    if not isinstance(host, str) or not host.strip() or len(host) > 253:
        raise ValueError('Mail host must be a bare hostname.')
    cleaned = host.strip().lower().rstrip('.')
    if not cleaned or '://' in cleaned or '/' in cleaned or ':' in cleaned \
            or '@' in cleaned or any(char.isspace() for char in cleaned):
        raise ValueError('Mail host must be a bare hostname (no scheme, path, port, or credentials).')
    resolve_public(cleaned)
    return cleaned


def _check_port(port, default):
    if port is None:
        return default
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise ValueError('Port must be an integer between 1 and 65535.')
    return port


def _check_timeout(timeout):
    if isinstance(timeout, bool) or not isinstance(timeout, int) or not 1 <= timeout <= 60:
        raise ValueError('Timeout must be an integer between 1 and 60 seconds.')
    return timeout


def _check_credentials(username, password):
    if not isinstance(username, str) or not username or len(username) > 512 \
            or not isinstance(password, str) or not password or len(password) > 1024:
        raise ValueError('Mailbox username and credential password are required.')
    return username, password


def _header_value(parsed, name):
    value = str(parsed.get(name, '')) if parsed else ''
    return ' '.join(value.split())[:MAX_HEADER_CHARS]


def send_mail(*, host, username, password, sender, recipients, subject, body,
              port=587, timeout=10):
    """Send one message over STARTTLS SMTP; returns recipient outcome."""
    host = _validate_host(host)
    port = _check_port(port, 587)
    timeout = _check_timeout(timeout)
    _check_credentials(username, password)
    if not isinstance(sender, str) or not _ADDRESS.fullmatch(sender):
        raise ValueError('Sender must be an email address.')
    if not isinstance(recipients, (list, tuple)) or not 1 <= len(recipients) <= MAX_RECIPIENTS:
        raise ValueError('Recipients must be a list of 1 to %d addresses.' % MAX_RECIPIENTS)
    for recipient in recipients:
        if not isinstance(recipient, str) or not _ADDRESS.fullmatch(recipient):
            raise ValueError('Invalid recipient address: %r' % (recipient,))
    if not isinstance(subject, str) or len(subject) > MAX_SUBJECT_CHARS \
            or '\n' in subject or '\r' in subject:
        raise ValueError('Subject must be a single line of at most %d characters.' % MAX_SUBJECT_CHARS)
    if not isinstance(body, str) or len(body) > MAX_BODY_CHARS:
        raise ValueError('Body must be text of at most %d characters.' % MAX_BODY_CHARS)
    message = EmailMessage()
    message['From'] = sender
    message['To'] = ', '.join(recipients)
    message['Subject'] = subject
    message.set_content(body)
    try:
        with smtplib.SMTP(host, port, timeout=timeout) as smtp:
            smtp.ehlo()
            smtp.starttls()
            smtp.login(username, password)
            refused = smtp.send_message(message)
    except (smtplib.SMTPException, OSError) as exc:
        raise ValueError('SMTP send failed (%s).' % type(exc).__name__) from exc
    return dict(sent=len(recipients), refused=sorted(refused) if refused else [])


def list_mail_headers(*, host, username, password, mailbox='INBOX', limit=25,
                      port=993, timeout=10):
    """List recent message headers (From/Subject/Date) over IMAP-SSL."""
    host = _validate_host(host)
    port = _check_port(port, 993)
    timeout = _check_timeout(timeout)
    _check_credentials(username, password)
    if not isinstance(mailbox, str) or not _MAILBOX.fullmatch(mailbox):
        raise ValueError('Invalid mailbox name.')
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 25:
        raise ValueError('Limit must be an integer between 1 and 25.')
    parser = email.parser.BytesParser(policy=email.policy.default)
    messages = []
    try:
        with imaplib.IMAP4_SSL(host, port, timeout=timeout) as box:
            box.login(username, password)
            box.select(mailbox, readonly=True)
            _typ, data = box.search(None, 'ALL')
            ids = (data[0].split() if data and data[0] else [])[-limit:]
            for message_id in reversed(ids):
                _typ, fetched = box.fetch(
                    message_id, '(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])')
                raw = b''
                for part in fetched or []:
                    if isinstance(part, tuple) and len(part) > 1 and isinstance(part[1], bytes):
                        raw = part[1]
                        break
                parsed = parser.parsebytes(raw) if raw else None
                messages.append(dict(id=message_id.decode('ascii', 'replace'),
                                     **{'from': _header_value(parsed, 'From'),
                                        'subject': _header_value(parsed, 'Subject'),
                                        'date': _header_value(parsed, 'Date')}))
    except (imaplib.IMAP4.error, OSError) as exc:
        raise ValueError('IMAP listing failed (%s).' % type(exc).__name__) from exc
    return dict(mailbox=mailbox, count=len(messages), messages=messages)
