"""Built-in Playwright browser automation; fresh same-origin context per task."""
import json
import os
from pathlib import Path
import sys
import time
import tempfile
from urllib.parse import urlsplit


def browser_disabled():
    """True when browser automation is switched off (pi5-4gb tight tier).

    GROVE_DISABLE_BROWSER=1 is set by default under GROVE_PROFILE=pi5-4gb:
    headless Chromium needs several hundred MiB before rendering, which a
    Pi 5 with ~2 GiB free cannot spare alongside a model. An explicit
    GROVE_DISABLE_BROWSER=0 re-enables it.
    """
    return os.environ.get('GROVE_DISABLE_BROWSER', '').strip().casefold() in ('1', 'true', 'yes', 'on')


def automate(url,actions=None,*,local=False):
    if browser_disabled():
        raise ValueError('Browser automation is disabled (GROVE_DISABLE_BROWSER=1, '
                         'set by the pi5-4gb tight profile). Chromium cannot fit '
                         'beside a model in about 2 GiB of free RAM; use text '
                         'fetching instead, or set GROVE_DISABLE_BROWSER=0 to '
                         're-enable it deliberately.')
    from web_access import public_url,resolve_public
    actions=[] if actions is None else actions
    if not isinstance(actions,list) or len(actions)>12:raise ValueError('Use up to twelve browser actions')
    normalized=[]
    for action in actions:
        if not isinstance(action,dict) or action.get('type') not in ('click','fill','wait','assert_text','assert_selector'):raise ValueError('Use click, fill, wait, assert_text or assert_selector actions')
        row={'type':action['type']}
        for field in ('selector','text'):
            value=action.get(field)
            if value is not None:
                if not isinstance(value,str) or len(value)>2000:raise ValueError('Browser selectors/text must be at most 2,000 characters')
                row[field]=value
        if row['type']!='assert_text' and not row.get('selector'):raise ValueError('This browser action needs a selector')
        if row['type'] in ('fill','assert_text') and not isinstance(row.get('text'),str):raise ValueError('This browser action needs text')
        normalized.append(row)
    if local:
        if not isinstance(url,str):raise ValueError('Specify a local application URL')
        parts=urlsplit(url)
        if parts.scheme!='http' or parts.hostname!='127.0.0.1' or parts.username or parts.password or not parts.port or parts.fragment:raise ValueError('Local browser testing uses an explicit http://127.0.0.1:PORT URL')
        address='127.0.0.1'
    else:
        url=public_url(url);parts=urlsplit(url);address=resolve_public(parts.hostname)[0]
    bundled=Path(__file__).resolve().parent.parent/'browsers'
    if bundled.is_dir():os.environ.setdefault('PLAYWRIGHT_BROWSERS_PATH',str(bundled))
    version_browser=Path(__file__).resolve().parent/'.browsers'
    if version_browser.is_dir():os.environ.setdefault('PLAYWRIGHT_BROWSERS_PATH',str(version_browser))
    ensure_browser()
    request=dict(url=url,host=parts.hostname,address=address,actions=normalized,local=local,
                 executable=os.environ.get('GROVE_BROWSER_EXECUTABLE'),noSandbox=os.environ.get('GROVE_BROWSER_NO_SANDBOX')=='1')
    with tempfile.TemporaryDirectory(prefix='grove-browser-') as folder:
        path=Path(folder)/'request.json';path.write_text(json.dumps(request),encoding='utf8')
        # Reuse bounded process/output supervision. Never invoke a shell.
        from rea_tools import _run
        try:raw=_run([sys.executable,str(Path(__file__).with_name('browser_worker.py')),str(path)],folder,60,label='Browser')
        except ValueError as error:raise ValueError('Browser automation failed or exceeded limits. Verify Chromium setup and host browser libraries and task selectors. '+str(error)) from None
        result=json.loads(raw)
        if not isinstance(result,dict) or not isinstance(result.get('text'),str):raise ValueError('Invalid browser evidence')
        return result


def ensure_browser():
    """First-use Chromium provisioning, serialized across requests/processes."""
    if os.environ.get('GROVE_BROWSER_EXECUTABLE'):return
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise ValueError('Install Grove runtime requirements to use the built-in browser') from None
    from file_locks import flock,LOCK_EX,LOCK_NB,LOCK_UN
    cache=Path(os.environ.get('LOCALAPPDATA') or os.environ.get('XDG_CACHE_HOME') or str(Path.home()/'.cache'))/'grove'
    cache.mkdir(parents=True,exist_ok=True)
    with (cache/'chromium-install.lock').open('a+b') as lock:
        deadline=time.monotonic()+240
        while True:
            try:flock(lock,LOCK_EX|LOCK_NB);break
            except BlockingIOError:
                if time.monotonic()>deadline:raise ValueError('Browser installation is busy; retry shortly') from None
                time.sleep(.1)
        try:
            with sync_playwright() as driver:
                if Path(driver.chromium.executable_path).is_file():return
            # Download only the supported Chromium runtime, never packages or system libraries.
            from rea_tools import _run
            try:_run([sys.executable,'-m','playwright','install','chromium'],str(cache),240,label='Chromium setup')
            except ValueError:
                raise ValueError('Automatic Chromium setup failed; check network access/platform support or set GROVE_BROWSER_EXECUTABLE') from None
        finally:flock(lock,LOCK_UN)
