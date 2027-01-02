"""Explicit frontend delivery map, independent of HTTP/application state."""
from pathlib import Path
from static_page import StaticPage

ROOT = Path(__file__).resolve().parent
# Keep this order in sync with dashboard.html; bootstrap must load last.
SCRIPTS = ('shared', 'dashboard', 'workspace', 'editor_loader', 'navigation', 'activity', 'autonomy_settings', 'user_settings', 'bootstrap')
OPTIONAL_SCRIPTS = ('research','applications','coding', 'writing', 'writing_recovery', 'chat_routing', 'icm')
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

# Restart detection: snapshot mtimes let /status tell the owner when the
# files on disk no longer match what this process is serving (the pages
# above are startup snapshots, so updates need a dashboard restart).
snapshot_mtimes = {}
for _page in [dashboard_page, *dashboard_assets.values()]:
    try:
        snapshot_mtimes[str(_page.path)] = _page.path.stat().st_mtime
    except OSError:
        pass


def restart_needed():
    """True when a served page/asset file changed on disk after startup."""
    for path, mtime in snapshot_mtimes.items():
        try:
            if Path(path).stat().st_mtime != mtime:
                return True
        except OSError:
            return True
    return False
