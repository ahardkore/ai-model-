"""Explicit frontend delivery map, independent of HTTP/application state."""
from pathlib import Path
from static_page import StaticPage

ROOT = Path(__file__).resolve().parent
# Keep this order in sync with dashboard.html; bootstrap must load last.
SCRIPTS = ('shared', 'dashboard', 'workspace', 'editor_loader', 'navigation', 'bootstrap')
OPTIONAL_SCRIPTS = ('coding', 'writing', 'writing_recovery')
dashboard_page = StaticPage(ROOT / 'dashboard.html')
dashboard_assets = {
    '/assets/dashboard.css': StaticPage(ROOT / 'web/dashboard.css', 'text/css; charset=utf-8'),
    **{f'/assets/{name}.js': StaticPage(ROOT / 'web' / f'{name}.js', 'text/javascript; charset=utf-8')
       for name in SCRIPTS + OPTIONAL_SCRIPTS},
}
