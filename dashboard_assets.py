"""Explicit frontend delivery map, independent of HTTP/application state."""
from pathlib import Path
from static_page import StaticPage

ROOT = Path(__file__).resolve().parent
# Keep this order in sync with dashboard.html; bootstrap must load last.
SCRIPTS = ('shared', 'dashboard', 'workspace', 'editor_loader', 'navigation', 'activity', 'autonomy_settings', 'user_settings', 'bootstrap')
OPTIONAL_SCRIPTS = ('research','applications','coding', 'writing', 'writing_recovery', 'chat_routing')
dashboard_page = StaticPage(ROOT / 'dashboard.html')
dashboard_assets = {
    '/assets/dialog.css': StaticPage(ROOT / 'web/dialog.css', 'text/css; charset=utf-8'),
    '/assets/dashboard.css': StaticPage(ROOT / 'web/dashboard.css', 'text/css; charset=utf-8'),
    **{f'/assets/{name}.js': StaticPage(ROOT / 'web' / f'{name}.js', 'text/javascript; charset=utf-8')
       for name in SCRIPTS + OPTIONAL_SCRIPTS},
}


# Snapshot versioned assets at process startup: a version URL can never serve
# different bytes later in the process. Unversioned compatibility URLs revalidate.
import hashlib
html = (ROOT / 'dashboard.html').read_bytes()
asset_versions = {}
for url, page in list(dashboard_assets.items()):
    data = page.path.read_bytes()
    versioned = url + '?v=' + hashlib.sha256(data).hexdigest()[:20]
    asset_versions[url] = versioned
    dashboard_assets[versioned] = StaticPage(page.path, page.content_type,
                                           data=data, immutable=True)
    html = html.replace(url.encode() + b'"', versioned.encode() + b'"')
import json
html = html.replace(b'</head>', ('<script id="assetVersions" type="application/json">' +
                                json.dumps(asset_versions) + '</script></head>').encode())
dashboard_page = StaticPage(ROOT / 'dashboard.html', data=html)
