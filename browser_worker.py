"""Built-in fresh-context Chromium driver, supervised by browser_access."""
import json
import sys
from urllib.parse import urlsplit


def main():
    from playwright.sync_api import sync_playwright, TimeoutError as BrowserTimeout
    request=json.loads(open(sys.argv[1],encoding='utf8').read())
    def origin(url):
        parts=urlsplit(url)
        return parts.scheme,parts.hostname,parts.port or (443 if parts.scheme=='https' else 80)
    scope=origin(request['url'])
    address=request['address']
    if ':' in address:address='['+address+']'
    args=['--no-proxy-server','--force-webrtc-ip-handling-policy=disable_non_proxied_udp']
    if not request['local']:args.append('--host-resolver-rules=MAP '+request['host']+' '+address+', EXCLUDE localhost')
    with sync_playwright() as driver:
        options=dict(headless=True,chromium_sandbox=not request['noSandbox'],args=args)
        if request.get('executable'):options['executable_path']=request['executable']
        browser=driver.chromium.launch(**options)
        try:
            context=browser.new_context(accept_downloads=False,service_workers='block',ignore_https_errors=False)
            def route_request(route):
                try:allowed=origin(route.request.url)==scope and urlsplit(route.request.url).scheme in ('https','http')
                except ValueError:allowed=False
                if allowed:route.continue_()
                else:route.abort()
            context.route('**/*',route_request)
            context.route_web_socket('**/*',lambda socket:socket.close())
            page=context.new_page()
            page.on('popup',lambda popup:popup.close())
            page.on('download',lambda download:download.cancel())
            page.set_default_timeout(4000)
            response=page.goto(request['url'],wait_until='domcontentloaded',timeout=20000)
            if response is None or response.status>=400:raise ValueError('Navigation failed')
            try:page.wait_for_load_state('networkidle',timeout=3000)
            except BrowserTimeout:pass
            steps=[]
            for action in request['actions']:
                locator=page.locator(action.get('selector','body'))
                kind=action['type']
                if kind=='click':locator.click()
                elif kind=='fill':locator.fill(action['text'])
                elif kind=='wait':locator.wait_for(state='visible')
                elif kind=='assert_selector':
                    if locator.count()==0:raise ValueError('Selector assertion failed')
                elif kind=='assert_text':
                    if action['text'] not in locator.inner_text():raise ValueError('Text assertion failed')
                if origin(page.url)!=scope:raise ValueError('Browser left task origin')
                steps.append(dict(type=kind,selector=action.get('selector','body')[:200],status='completed'))
            text=page.locator('body').inner_text(timeout=5000)
            print(json.dumps(dict(url=page.url,title=page.title()[:300],text=text[:12000],truncated=len(text)>12000,
                steps=steps,scope='explicit local application' if request['local'] else 'same public origin; pinned DNS',
                limitation='Fresh browser session. No accounts persisted. Same-origin actions may have side effects; interception is not a network sandbox.'),ensure_ascii=False))
        finally:browser.close()


if __name__=='__main__':main()
