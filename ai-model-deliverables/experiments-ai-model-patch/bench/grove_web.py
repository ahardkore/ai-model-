"""Opt-in web access for Grove, behind one gate.

Modes
  * allowlist (option 1 and 2): one page on your request, or pages you scheduled. Only hosts on
    ``allowlist`` are reachable.
  * open (option 3): ``browse URL`` reaches only hosts you approved one by one with
    ``approve-domain``. Open browsing is a separate switch (``open_browsing``) and is off by default.

The gate (every mode, in this order; any failure refuses and nothing is fetched or stored)
  1. the controls: ``enabled`` is true, and for open mode ``open_browsing`` is true
  2. address: http or https only, no user name or password in the address
  3. blocklists: the host, or any parent domain, is on the malware list or the adult list (never overridable),
     or on the ads list unless you allowed it with ``allow-ads``.
     Blocklists are installed with ``update-blocklists`` and are required before any fetch.
     They apply to approved and allowlisted hosts too.
  4. approval: allowlist mode needs the host on ``allowlist``; open mode needs ``approved_domains``
  5. redirects: each redirect target passes steps 2 to 4
  6. robots.txt for the GroveFetch user agent (missing file means no rules; any other error means no)
  7. content: HTML or plain text only, at most 2 MiB, 20 seconds
  8. content screen: pages with active embeds (iframe, object, embed, applet) or with adult-content
     terms in the title or body are refused

What it does not do: run downloaded content, follow links on its own, submit forms or log in, send
cookies, download files, or train or change a model, code, or settings. The writes are limited to
``<library>/web/`` and the library ``user/`` folder. A blocklist is a list, not a guarantee: a page
that is not on any list still gets past steps 3 and 8 if it avoids the listed terms. Open browsing
is therefore limited to domains you approved.

    python bench/grove_web.py update-blocklists
    python bench/grove_web.py enable
    python bench/grove_web.py open-on
    python bench/grove_web.py approve-domain docs.example.org
    python bench/grove_web.py browse https://docs.example.org/page.html --subject homesteading
    python bench/grove_web.py disable      # stops everything at once
"""
import argparse
import hashlib
import io
import json
import re
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import library_learn as ll  # noqa: E402
from corpus_public import _Text, normalize  # noqa: E402

DEFAULT_LIBRARY = HERE.parent / 'data' / 'public-corpus'
USER_AGENT = 'GroveFetch/1.0 (user-approved; the device owner controls this)'
ROBOTS_TOKEN = 'GroveFetch'
MAX_BYTES = 2 * 1024 * 1024
TIMEOUT = 20
MIN_INTERVAL_HOURS = 24
ALLOWED_TYPES = ('text/html', 'text/plain')
SUBJECTS = ll.SUBJECTS
# Each source is a fixed GitHub tarball. Files are copied under the names in the tuple.
BLOCKLIST_SOURCES = {
    'stevenblack': ('https://codeload.github.com/StevenBlack/hosts/tar.gz/refs/heads/master', {
        'unified': 'hosts-master/hosts',                          # malware, ads and trackers together
        'adult': 'hosts-master/alternates/porn-only/hosts',       # adult content
    }),
    'adaway': ('https://codeload.github.com/AdAway/adaway.github.io/tar.gz/refs/heads/master', {
        'ads': 'adaway.github.io-master/hosts.txt',               # mobile ad and analytics providers
    }),
}
ACTIVE_CONTENT = re.compile(r'<\s*(iframe|object|embed|applet)\b', re.I)
ADULT_TERMS = re.compile(r'\b(pornography|porn|xxx|nsfw|hentai|onlyfans|escort service)\b', re.I)


class Refused(Exception):
    """Raised when a request breaks a control. Nothing is fetched or stored."""


def web_dir(library):
    return Path(library) / 'web'


def load_state(library):
    path = web_dir(library) / 'web.json'
    state = json.loads(path.read_text(encoding='utf8')) if path.exists() else {}
    state.setdefault('enabled', False)
    state.setdefault('open_browsing', False)
    state.setdefault('allowlist', [])
    state.setdefault('approved_domains', [])
    state.setdefault('schedule', [])
    state.setdefault('last_run', {})
    return state


def save_state(library, state):
    web_dir(library).mkdir(parents=True, exist_ok=True)
    (web_dir(library) / 'web.json').write_text(json.dumps(state, indent=1), encoding='utf8')


def audit(library, **event):
    web_dir(library).mkdir(parents=True, exist_ok=True)
    event['time'] = int(time.time())
    with (web_dir(library) / 'web_log.jsonl').open('a', encoding='utf8') as file:
        file.write(json.dumps(event, ensure_ascii=False) + '\n')


def host_of(url):
    return (urlparse(url).hostname or '').lower()


# ---- blocklists -------------------------------------------------------------

def parse_hosts(text):
    domains = set()
    for line in text.splitlines():
        parts = line.split('#', 1)[0].split()
        if len(parts) >= 2 and parts[0] in ('0.0.0.0', '127.0.0.1'):
            name = parts[1].lower()
            if name not in ('localhost', 'localhost.localdomain', 'local', '0.0.0.0'):
                domains.add(name)
    return domains


def update_blocklists(library):
    """Download the lists from the fixed sources above. Run only when the owner asks."""
    target = web_dir(library) / 'blocklists'
    target.mkdir(parents=True, exist_ok=True)
    index = {'sources': {k: v[0] for k, v in BLOCKLIST_SOURCES.items()},
             'updated': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'lists': {}}
    for source, (url, members) in BLOCKLIST_SOURCES.items():
        with urllib.request.urlopen(url, timeout=600) as response:
            archive = response.read()
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            for name, member in members.items():
                data = tar.extractfile(member).read()
                (target / f'{name}.hosts').write_bytes(data)
                index['lists'][name] = dict(entries=len(parse_hosts(data.decode('utf8', 'replace'))),
                                            sha256=hashlib.sha256(data).hexdigest())
    (target / 'index.json').write_text(json.dumps(index, indent=1), encoding='utf8')
    audit(library, mode='control', change='update-blocklists', lists=index['lists'])
    return index


def load_blocklists(library):
    """Three tiers. 'hard' (malware and adult) can never be overridden. 'ads' can be overridden by the owner.

    The unified list mixes ads and malware, so malware is the unified list minus the ads list. A domain on
    the ads list is therefore in the ads tier only. A domain on the ads list can still host malware in
    principle; that is the residual risk of the override.
    """
    target = web_dir(library) / 'blocklists'
    raw = {}
    for name in ('unified', 'adult', 'ads'):
        path = target / f'{name}.hosts'
        if not path.exists():
            raise Refused('blocklists are not installed; run update-blocklists first')
        raw[name] = parse_hosts(path.read_text(encoding='utf8', errors='replace'))
    return {'malware': raw['unified'] - raw['ads'], 'adult': raw['adult'], 'ads': raw['ads']}


def listed(host, domains):
    """True when the host or any parent domain is listed (example.com also covers a.example.com)."""
    parts = host.split('.')
    return any('.'.join(parts[i:]) in domains for i in range(len(parts)))


# ---- the gate ---------------------------------------------------------------

def gate_address(url, state, lists, mode):
    parts = urlparse(url)
    if parts.scheme not in ('http', 'https') or not parts.hostname:
        raise Refused('only http and https addresses are allowed')
    if parts.username or parts.password:
        raise Refused('addresses with a user name or password are not allowed')
    host = host_of(url)
    if listed(host, lists['malware']):
        raise Refused(f'{host} is on the malware list (not overridable)')
    if listed(host, lists['adult']):
        raise Refused(f'{host} is on the adult content list (not overridable)')
    if listed(host, lists['ads']) and not listed(host, set(state.get('ad_overrides', []))):
        raise Refused(f'{host} is on the ads list; the owner can allow it with allow-ads')
    if mode == 'open':
        if not state['open_browsing']:
            raise Refused('open browsing is off (open_browsing: false)')
        if host not in state['approved_domains']:
            raise Refused(f'{host} has not been approved for open browsing')
    elif host not in state['allowlist']:
        raise Refused(f'{host} is not on the allowlist')


def permit_for(state, lists, mode):
    def permit(url):
        gate_address(url, state, lists, mode)
    return permit


def screen_content(title, text):
    if ACTIVE_CONTENT.search(text):
        raise Refused('page embeds active content (iframe, object, embed or applet)')
    if ADULT_TERMS.search(title) or ADULT_TERMS.search(text):
        raise Refused('page contains adult-content terms')


# ---- network ---------------------------------------------------------------

class _CheckedRedirects(urllib.request.HTTPRedirectHandler):
    def __init__(self, permit):
        self.permit = permit

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.permit(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url, permit):
    opener = urllib.request.build_opener(_CheckedRedirects(permit))
    request = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
    return opener.open(request, timeout=TIMEOUT)


def robots_allows(url, permit):
    parts = urlparse(url)
    robots_url = f'{parts.scheme}://{parts.netloc}/robots.txt'
    try:
        with _open(robots_url, permit) as response:
            body = response.read(MAX_BYTES).decode('utf8', errors='replace')
    except urllib.error.HTTPError as error:
        return error.code in (404, 410)          # no robots.txt means no rules; any other error means do not fetch
    except Refused:
        raise
    except Exception:
        return False
    parser = RobotFileParser()
    parser.parse(body.splitlines())
    return parser.can_fetch(ROBOTS_TOKEN, url)


def fetch_text(url, state, lists, mode):
    """Return (title, text) for one page that passes the whole gate."""
    permit = permit_for(state, lists, mode)
    permit(url)
    if not robots_allows(url, permit):
        raise Refused('robots.txt does not allow GroveFetch to read this page')
    with _open(url, permit) as response:
        kind = (response.headers.get_content_type() or '').lower()
        if kind not in ALLOWED_TYPES:
            raise Refused(f'content type {kind or "unknown"} is not HTML or plain text')
        raw = response.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise Refused('page is larger than 2 MiB')
    html = raw.decode('utf8', errors='replace')
    title = urlparse(url).path.rsplit('/', 1)[-1] or host_of(url)
    if 'html' in kind:
        match = re.search(r'<title[^>]*>(.*?)</title>', html, re.I | re.S)
        if match:
            title = ' '.join(match.group(1).split()) or title
        screen_content(title, html)
        parser = _Text()
        parser.feed(html)
        text = ''.join(parser.parts)
    else:
        screen_content(title, html)
        text = html
    text = normalize(text)
    if len(text) < 200:
        raise Refused('too little text on this page to be useful')
    return title, text


def store(library, url, title, subject, text):
    """Add the page to the library. Returns the entry, or None if the same text is already there."""
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / 'page.txt'
        source.write_text(text, encoding='utf8')
        stamp = time.strftime('%Y-%m-%d', time.gmtime())
        try:
            ll.add(library, source, title, subject, f'fetched from {url} on {stamp}; check the site terms')
        except SystemExit:
            return None
    manifest = ll.load_manifest(library)
    entry = manifest['sources'][-1]
    entry['origin_url'] = url
    entry['fetched'] = stamp
    ll.save_manifest(library, manifest)
    return entry


def fetch(library, url, subject='user', user_request=False, mode='allowlist'):
    """One page on your explicit request (mode 'allowlist' or 'open'). Scheduled runs go through sync()."""
    state = load_state(library)
    if not state['enabled']:
        raise Refused('web access is off (enabled: false in web/web.json)')
    if not user_request:
        raise Refused('fetch needs an explicit request')
    if subject not in SUBJECTS:
        raise Refused(f"subject must be one of: {', '.join(SUBJECTS)}")
    try:
        lists = load_blocklists(library)
        title, text = fetch_text(url, state, lists, mode)
    except Refused as refusal:
        audit(library, mode=mode, url=url, result='refused', reason=str(refusal))
        raise
    except Exception as error:
        audit(library, mode=mode, url=url, result='error', reason=str(error)[:200])
        raise Refused(f'could not read the page: {error}')
    entry = store(library, url, title, subject, text)
    result = 'unchanged' if entry is None else 'stored'
    audit(library, mode=mode, url=url, result=result, characters=len(text))
    return result, entry


def sync(library, now=None):
    """Scheduled pages (allowlist mode only). Re-reads the controls before every URL."""
    now = time.time() if now is None else now
    report = []
    for item in list(load_state(library)['schedule']):
        state = load_state(library)                     # re-read: a disable takes effect at once
        if not state['enabled']:
            report.append(('off', 'web access is off; nothing fetched'))
            break
        url = item['url']
        every = max(float(item.get('every_hours', MIN_INTERVAL_HOURS)), MIN_INTERVAL_HOURS)
        if now - state['last_run'].get(url, 0) < every * 3600:
            report.append((url, 'not due yet'))
            continue
        state['last_run'][url] = now
        save_state(library, state)
        try:
            result, _ = fetch(library, url, item.get('subject', 'user'), user_request=True, mode='allowlist')
            report.append((url, result))
        except Refused as refusal:
            report.append((url, f'refused: {refusal}'))
    return report


# ---- command line -----------------------------------------------------------

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--library', type=Path, default=DEFAULT_LIBRARY)
    sub = parser.add_subparsers(dest='command', required=True)
    for name in ('enable', 'disable', 'open-on', 'open-off', 'status', 'sync', 'log', 'update-blocklists'):
        sub.add_parser(name)
    p = sub.add_parser('allow'); p.add_argument('host')
    p = sub.add_parser('unallow'); p.add_argument('host')
    p = sub.add_parser('allow-ads'); p.add_argument('host')
    p = sub.add_parser('revoke-ads'); p.add_argument('host')
    p = sub.add_parser('approve-domain'); p.add_argument('host')
    p = sub.add_parser('revoke-domain'); p.add_argument('host')
    p = sub.add_parser('fetch'); p.add_argument('url'); p.add_argument('--subject', default='user', choices=SUBJECTS)
    p = sub.add_parser('browse'); p.add_argument('url'); p.add_argument('--subject', default='user', choices=SUBJECTS)
    p = sub.add_parser('schedule'); p.add_argument('url'); p.add_argument('--hours', type=float, default=MIN_INTERVAL_HOURS)
    p.add_argument('--subject', default='user', choices=SUBJECTS)
    p = sub.add_parser('unschedule'); p.add_argument('url')
    args = parser.parse_args(argv)
    library = args.library
    try:
        state = load_state(library)
        if args.command in ('enable', 'disable', 'open-on', 'open-off'):
            change = {'enable': ('enabled', True), 'disable': ('enabled', False),
                      'open-on': ('open_browsing', True), 'open-off': ('open_browsing', False)}[args.command]
            state[change[0]] = change[1]
            save_state(library, state); audit(library, mode='control', change=args.command)
        elif args.command in ('allow-ads', 'revoke-ads'):
            host = args.host.lower()
            overrides = state.setdefault('ad_overrides', [])
            if args.command == 'allow-ads':
                if host not in overrides:
                    overrides.append(host)
            else:
                state['ad_overrides'] = [h for h in overrides if h != host]
            save_state(library, state); audit(library, mode='control', change=args.command, host=host)
        elif args.command in ('allow', 'unallow', 'approve-domain', 'revoke-domain'):
            host = args.host.lower()
            key = 'allowlist' if args.command in ('allow', 'unallow') else 'approved_domains'
            if args.command.startswith(('allow', 'approve')):
                if host not in state[key]:
                    state[key].append(host)
            else:
                state[key] = [h for h in state[key] if h != host]
            save_state(library, state); audit(library, mode='control', change=args.command, host=host)
        elif args.command == 'schedule':
            lists = load_blocklists(library)
            gate_address(args.url, state, lists, 'allowlist')
            state['schedule'] = [i for i in state['schedule'] if i['url'] != args.url] + [
                dict(url=args.url, every_hours=max(args.hours, MIN_INTERVAL_HOURS), subject=args.subject)]
            save_state(library, state); audit(library, mode='control', change='schedule', url=args.url)
        elif args.command == 'unschedule':
            state['schedule'] = [i for i in state['schedule'] if i['url'] != args.url]
            save_state(library, state); audit(library, mode='control', change='unschedule', url=args.url)
        elif args.command in ('fetch', 'browse'):
            mode = 'open' if args.command == 'browse' else 'allowlist'
            result, entry = fetch(library, args.url, args.subject, user_request=True, mode=mode)
            print(result, '' if entry is None else f"{entry['id']}: {entry['title']}")
        elif args.command == 'update-blocklists':
            index = update_blocklists(library)
            print(json.dumps(index['lists'], indent=1))
        elif args.command == 'sync':
            for url, outcome in sync(library):
                print(url, outcome)
        elif args.command == 'status':
            print(json.dumps({k: state.get(k, []) if k not in ('enabled', 'open_browsing') else state[k]
                          for k in ('enabled', 'open_browsing', 'allowlist', 'approved_domains', 'ad_overrides', 'schedule')}, indent=1))
        elif args.command == 'log':
            log = web_dir(library) / 'web_log.jsonl'
            print(log.read_text(encoding='utf8') if log.exists() else 'no entries')
    except Refused as refusal:
        print('Refused:', refusal)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
