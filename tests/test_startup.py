"""Lazy numerical specialists and efficient static dashboard responses."""
import gzip
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from deferred_module import DeferredModule
from static_page import StaticPage, accepts_gzip


class Startup(unittest.TestCase):
    def test_assistant_and_dashboard_import_without_numpy(self):
        for module in ('assistant', 'dashboard'):
            result = subprocess.run([sys.executable, '-B', '-c',
                f'import {module}, sys; assert "numpy" not in sys.modules; '
                'assert "llama_cpp" not in sys.modules; assert "onnxruntime" not in sys.modules'],
                capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_lazy_attribute_uses_normal_import_and_preserves_errors(self):
        module = Mock(answer=lambda: 'ready')
        with patch('deferred_module.import_module', return_value=module) as load:
            lazy = DeferredModule('specialist')
            load.assert_not_called()
            self.assertEqual(lazy.answer(), 'ready')
            load.assert_called_once_with('specialist')
        with self.assertRaises(ModuleNotFoundError):
            DeferredModule('grove_nonexistent_test_module').answer()

    def test_gzip_quality_negotiation(self):
        for value in ('gzip', 'br, gzip;q=0.5', '*;q=1'):
            self.assertTrue(accepts_gzip(value), value)
        for value in ('', 'br', 'gzip;q=0', '*;q=1,gzip;q=0', 'gzip;q=bad', 'gzip;q=2'):
            self.assertFalse(accepts_gzip(value), value)

    def test_static_identity_compression_revalidation_and_cache(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'page.html'
            data = b'<html>Grove</html>' * 1000
            path.write_bytes(data)
            page = StaticPage(path)
            with patch.object(Path, 'read_bytes', autospec=True, return_value=data) as read:
                code, headers, body = page.response()
                self.assertEqual((code, body), (200, data))
                self.assertEqual(int(headers['Content-Length']), len(data))
                tag = headers['ETag']
                code, headers, body = page.response('gzip')
                self.assertEqual(gzip.decompress(body), data)
                self.assertLess(len(body), len(data))
                self.assertEqual(headers['Content-Encoding'], 'gzip')
                self.assertEqual(headers['Cache-Control'], 'private, no-cache')
                self.assertEqual(page.response('gzip', tag)[0::2], (304, b''))
                self.assertEqual(page.response('', '"other", '+tag)[0], 304)
                self.assertEqual(page.response('', '*')[0], 304)
                self.assertEqual(read.call_count, 1)
            path.write_bytes(b'new page')
            code, headers, body = page.response('', tag)
            self.assertEqual((code, body), (200, b'new page'))
            self.assertNotEqual(headers['ETag'], tag)

    def test_authorized_dashboard_uses_static_response(self):
        import dashboard
        handler = object.__new__(dashboard.Handler)
        handler.path = '/'
        handler.headers = {'Accept-Encoding': 'gzip', 'If-None-Match': 'tag'}
        handler.send_response = Mock(); handler.send_header = Mock(); handler.end_headers = Mock()
        handler.wfile = Mock()
        with patch.object(dashboard.dashboard_page, 'response', return_value=(304, {'ETag': 'tag'}, b'')) as response:
            handler.get_authorized()
        response.assert_called_once_with('gzip', 'tag')
        handler.send_response.assert_called_once_with(304)
        handler.wfile.write.assert_not_called()


    def test_assets_have_correct_types_and_compress_and_revalidate(self):
        import dashboard
        for url, asset in dashboard.dashboard_assets.items():
            with self.subTest(url=url):
                code, headers, body = asset.response('gzip')
                self.assertEqual(code, 200)
                self.assertTrue(gzip.decompress(body))
                expected = 'text/css' if url.split('?')[0].endswith('.css') else 'text/javascript'
                self.assertTrue(headers['Content-Type'].startswith(expected))
                self.assertEqual(asset.response('gzip', headers['ETag'])[0], 304)

    def test_unknown_assets_are_not_resolved_from_request_paths(self):
        import dashboard
        for path in ('/assets/../settings.json', '/assets/settings.json', '/assets/%2e%2e/settings.json'):
            handler = object.__new__(dashboard.Handler)
            handler.path = path; handler.send_error = Mock()
            handler.get_authorized()
            handler.send_error.assert_called_once_with(404)

    def test_assets_require_authorization_before_reading(self):
        import dashboard
        handler = object.__new__(dashboard.Handler)
        handler.path = '/assets/dashboard.js'
        handler.authorized = Mock(return_value=False)
        handler.get_authorized = Mock()
        handler.do_GET()
        handler.get_authorized.assert_not_called()


    def test_frontend_dependency_order_and_allowlist_match_document(self):
        from html.parser import HTMLParser
        import dashboard_assets
        class Assets(HTMLParser):
            def __init__(self):
                super().__init__(); self.scripts = []; self.styles = []; self.deferred = []
            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if tag == 'script' and 'src' in attrs:
                    self.scripts.append(attrs['src'])
                    self.deferred.append('defer' in attrs)
                if tag == 'link' and attrs.get('rel') == 'stylesheet':
                    self.styles.append(attrs['href'])
        parser = Assets()
        parser.feed(Path('dashboard.html').read_text())
        self.assertEqual(parser.scripts, [f'/assets/{name}.js' for name in dashboard_assets.SCRIPTS])
        self.assertEqual(parser.styles, ['/assets/dashboard.css', '/assets/dialog.css'])
        self.assertEqual(set(parser.scripts + parser.styles) | {f'/assets/{name}.js' for name in dashboard_assets.OPTIONAL_SCRIPTS}, {url.split('?')[0] for url in dashboard_assets.dashboard_assets})
        self.assertTrue(set(parser.scripts).isdisjoint({f'/assets/{name}.js' for name in dashboard_assets.OPTIONAL_SCRIPTS}))
        self.assertTrue(all(parser.deferred))
        self.assertEqual(dashboard_assets.SCRIPTS[0], 'shared')
        self.assertEqual(dashboard_assets.SCRIPTS[-1], 'bootstrap')


if __name__ == '__main__':
    unittest.main()
