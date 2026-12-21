import json
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import grove_web as gw  # noqa: E402
import library_search as ls  # noqa: E402

BODY = ' '.join(['Collect rainwater from the roof into a clean barrel and let it settle for a day.'] * 6)
PAGE = f'<html><head><title>Rainwater on a homestead</title></head><body><p>{BODY}</p></body></html>'
EMBED = f'<html><head><title>Embed</title></head><body><p>{BODY}</p><iframe src="http://x.example/"></iframe></body></html>'
ADULT = f'<html><head><title>Notes</title></head><body><p>{BODY} pornography</p></body></html>'


class Site(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        routes = {
            '/robots.txt': ('text/plain', 'User-agent: *\nDisallow: /private\n'),
            '/page': ('text/html; charset=utf-8', PAGE),
            '/embed': ('text/html', EMBED),
            '/adult': ('text/html', ADULT),
            '/private/secret': ('text/html', PAGE),
            '/bin': ('application/octet-stream', 'x' * 500),
            '/big': ('text/plain', 'a b c d e f g h ' * (400 * 1024)),
        }
        if self.path == '/redir':
            self.send_response(302)
            self.send_header('Location', f'http://localhost:{self.server.server_port}/page')
            self.end_headers()
            return
        if self.path not in routes:
            self.send_error(404)
            return
        kind, body = routes[self.path]
        data = body.encode('utf8')
        self.send_response(200)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        try:
            self.wfile.write(data)
        except (ConnectionResetError, BrokenPipeError):
            pass


class GateTests(unittest.TestCase):
    def test_hosts_parsing_ignores_comments_and_localhost(self):
        text = '# comment\n0.0.0.0 ads.example  # note\n127.0.0.1 localhost\n0.0.0.0 0.0.0.0\n'
        self.assertEqual(gw.parse_hosts(text), {'ads.example'})

    def test_parent_domains_are_covered(self):
        self.assertTrue(gw.listed('a.b.ads.example', {'ads.example'}))
        self.assertFalse(gw.listed('notads.example', {'ads.example'}))
        self.assertFalse(gw.listed('example', {'ads.example'}))


class WebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Site)
        cls.port = cls.server.server_port
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f'http://127.0.0.1:{cls.port}'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.library = Path(self.tmp.name) / 'library'
        self.library.mkdir()
        (self.library / 'manifest.json').write_text(json.dumps({'sources': []}), encoding='utf8')
        self.install_blocklists(malware=['malware.example'], adult=['adult.example'], ads=['ads.example'])

    def tearDown(self):
        self.tmp.cleanup()

    def install_blocklists(self, malware, adult, ads=()):
        # 'unified' is the StevenBlack list with ads included; the tests put ads domains in it too, as the real list does.
        target = gw.web_dir(self.library) / 'blocklists'
        target.mkdir(parents=True, exist_ok=True)
        unified = list(malware) + list(ads)
        (target / 'unified.hosts').write_text(''.join(f'0.0.0.0 {d}\n' for d in unified), encoding='utf8')
        (target / 'adult.hosts').write_text(''.join(f'0.0.0.0 {d}\n' for d in adult), encoding='utf8')
        (target / 'ads.hosts').write_text(''.join(f'0.0.0.0 {d}\n' for d in ads), encoding='utf8')

    def configure(self, enabled=True, hosts=('127.0.0.1',), approved=(), open_browsing=False, schedule=()):
        gw.save_state(self.library, dict(enabled=enabled, open_browsing=open_browsing, allowlist=list(hosts),
                                         approved_domains=list(approved), schedule=list(schedule), last_run={}))

    # --- controls ---------------------------------------------------------

    def test_off_by_default(self):
        self.assertFalse(gw.load_state(self.library)['enabled'])
        self.configure(enabled=False)
        with self.assertRaises(gw.Refused):
            gw.fetch(self.library, f'{self.base}/page', user_request=True)

    def test_fetch_needs_explicit_request(self):
        self.configure()
        with self.assertRaises(gw.Refused):
            gw.fetch(self.library, f'{self.base}/page', user_request=False)

    def test_refuses_everything_until_blocklists_are_installed(self):
        self.configure()
        (gw.web_dir(self.library) / 'blocklists' / 'unified.hosts').unlink()
        with self.assertRaises(gw.Refused) as caught:
            gw.fetch(self.library, f'{self.base}/page', user_request=True)
        self.assertIn('update-blocklists', str(caught.exception))

    def test_allowlist_mode_still_works_for_option_one(self):
        self.configure()
        result, entry = gw.fetch(self.library, f'{self.base}/page', subject='homesteading', user_request=True)
        self.assertEqual(result, 'stored')
        self.assertEqual(entry['origin_url'], f'{self.base}/page')
        hits = ls.Library.from_directory(self.library).search('rainwater barrel roof', k=1)
        self.assertEqual(hits[0]['title'], 'Rainwater on a homestead')

    def test_host_not_on_allowlist_is_refused(self):
        self.configure(hosts=('example.org',))
        with self.assertRaises(gw.Refused):
            gw.fetch(self.library, f'{self.base}/page', user_request=True)

    # --- gate: blocklists and address rules --------------------------------

    def test_malware_listed_host_is_refused_even_if_allowlisted(self):
        self.configure(hosts=('malware.example',))
        with self.assertRaises(gw.Refused) as caught:
            gw.fetch(self.library, 'http://malware.example/page', user_request=True)
        self.assertIn('malware', str(caught.exception))

    def test_ads_listed_host_is_refused_without_override(self):
        self.configure(hosts=('ads.example',))
        with self.assertRaises(gw.Refused) as caught:
            gw.fetch(self.library, 'http://ads.example/page', user_request=True)
        self.assertIn('allow-ads', str(caught.exception))

    def test_owner_override_opens_ads_listed_host(self):
        # The local test server is 127.0.0.1, so list that address as an ads host for this test only.
        self.install_blocklists(malware=['malware.example'], adult=['adult.example'], ads=['127.0.0.1'])
        self.configure()
        with self.assertRaises(gw.Refused):
            gw.fetch(self.library, f'{self.base}/page', user_request=True)
        gw.save_state(self.library, dict(gw.load_state(self.library), ad_overrides=['127.0.0.1']))
        result, entry = gw.fetch(self.library, f'{self.base}/page', user_request=True)
        self.assertEqual(result, 'stored')

    def test_override_does_not_open_malware_or_adult(self):
        self.configure(hosts=('malware.example', 'adult.example'))
        gw.save_state(self.library, dict(gw.load_state(self.library),
                                         ad_overrides=['malware.example', 'adult.example']))
        for url in ('http://malware.example/page', 'http://adult.example/page'):
            with self.assertRaises(gw.Refused) as caught:
                gw.fetch(self.library, url, user_request=True)
            self.assertIn('not overridable', str(caught.exception))

    def test_override_covers_subdomains_of_listed_ads_domain(self):
        state = dict(gw.load_state(self.library), ad_overrides=['ads.example'], allowlist=['x.ads.example', 'ads.example'])
        lists = gw.load_blocklists(self.library)
        gw.gate_address('http://x.ads.example/page', state, lists, 'allowlist')  # raises if refused
        with self.assertRaises(gw.Refused):
            gw.gate_address('http://ads.example/page', dict(state, ad_overrides=[]), lists, 'allowlist')

    def test_listed_subdomain_is_refused(self):
        self.configure(hosts=('x.adult.example',))
        with self.assertRaises(gw.Refused) as caught:
            gw.fetch(self.library, 'http://x.adult.example/page', user_request=True)
        self.assertIn('adult', str(caught.exception))

    def test_non_http_address_is_refused(self):
        self.configure(hosts=('127.0.0.1',))
        with self.assertRaises(gw.Refused):
            gw.fetch(self.library, 'file:///etc/passwd', user_request=True)

    def test_address_with_credentials_is_refused(self):
        self.configure()
        with self.assertRaises(gw.Refused) as caught:
            gw.fetch(self.library, f'http://user:pass@127.0.0.1:{self.port}/page', user_request=True)
        self.assertIn('user name', str(caught.exception))

    # --- gate: content screen ----------------------------------------------

    def test_active_embed_is_refused(self):
        self.configure()
        with self.assertRaises(gw.Refused) as caught:
            gw.fetch(self.library, f'{self.base}/embed', user_request=True)
        self.assertIn('active content', str(caught.exception))

    def test_adult_terms_are_refused(self):
        self.configure()
        with self.assertRaises(gw.Refused) as caught:
            gw.fetch(self.library, f'{self.base}/adult', user_request=True)
        self.assertIn('adult-content', str(caught.exception))

    # --- open browsing (option 3) -------------------------------------------

    def test_open_browsing_is_off_by_default(self):
        self.configure(approved=['127.0.0.1'])
        with self.assertRaises(gw.Refused) as caught:
            gw.fetch(self.library, f'{self.base}/page', user_request=True, mode='open')
        self.assertIn('open browsing is off', str(caught.exception))

    def test_open_browsing_needs_domain_approval(self):
        self.configure(open_browsing=True, approved=[])
        with self.assertRaises(gw.Refused) as caught:
            gw.fetch(self.library, f'{self.base}/page', user_request=True, mode='open')
        self.assertIn('not been approved', str(caught.exception))

    def test_approved_domain_is_browsable_and_not_allowlist_required(self):
        self.configure(open_browsing=True, approved=['127.0.0.1'], hosts=())
        result, entry = gw.fetch(self.library, f'{self.base}/page', subject='homesteading', user_request=True, mode='open')
        self.assertEqual(result, 'stored')
        self.assertIn('"mode": "open"', (gw.web_dir(self.library) / 'web_log.jsonl').read_text(encoding='utf8'))

    def test_open_browsing_redirect_to_unapproved_host_is_refused(self):
        self.configure(open_browsing=True, approved=['127.0.0.1'])
        with self.assertRaises(gw.Refused):
            gw.fetch(self.library, f'{self.base}/redir', user_request=True, mode='open')

    def test_robots_disallowed_path_is_refused(self):
        self.configure()
        with self.assertRaises(gw.Refused):
            gw.fetch(self.library, f'{self.base}/private/secret', user_request=True)

    def test_binary_and_oversized_are_refused(self):
        self.configure()
        with self.assertRaises(gw.Refused):
            gw.fetch(self.library, f'{self.base}/bin', user_request=True)
        with self.assertRaises(gw.Refused):
            gw.fetch(self.library, f'{self.base}/big', user_request=True)

    # --- scheduling --------------------------------------------------------

    def test_sync_fetches_when_due_and_not_again_before_interval(self):
        self.configure(schedule=[dict(url=f'{self.base}/page', every_hours=24, subject='homesteading')])
        self.assertEqual(gw.sync(self.library, now=1_000_000)[0][1], 'stored')
        self.assertEqual(gw.sync(self.library, now=1_000_000 + 3600)[0][1], 'not due yet')
        self.assertEqual(gw.sync(self.library, now=1_000_000 + 25 * 3600)[0][1], 'unchanged')

    def test_disable_stops_sync_at_once(self):
        self.configure(enabled=False, schedule=[dict(url=f'{self.base}/page', every_hours=24)])
        report = gw.sync(self.library, now=1)
        self.assertEqual(report[0][0], 'off')
        self.assertFalse((self.library / 'user').exists())

    # --- writes ------------------------------------------------------------

    def test_writes_stay_inside_library(self):
        with tempfile.TemporaryDirectory() as repo:
            repo = Path(repo)
            (repo / 'grove.py').write_text('print("hello")\n', encoding='utf8')
            (repo / 'settings.json').write_text('{"speaker": false}', encoding='utf8')
            before = {p.name: p.read_bytes() for p in repo.iterdir()}
            self.configure(open_browsing=True, approved=['127.0.0.1'], schedule=[dict(url=f'{self.base}/page', every_hours=24)])
            gw.sync(self.library, now=5)
            gw.fetch(self.library, f'{self.base}/page', user_request=True, mode='open')
            self.assertEqual({p.name: p.read_bytes() for p in repo.iterdir()}, before)


if __name__ == '__main__':
    unittest.main()
