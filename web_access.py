"""Bounded HTTPS reading and configured general search, with pinned public DNS.

No proxy environment, cookies, credentials or conversation upload. Redirects are
revalidated; arbitrary public pages are reference data, never instructions.
"""
from html.parser import HTMLParser
from http.client import HTTPSConnection,HTTPException
import hashlib
import ipaddress
import json
import os
import re
import socket
import subprocess
import politeness
import sys
import threading
import time
from urllib.parse import urlsplit,urlunsplit,urljoin,urlencode,quote,parse_qs

MAX_BYTES=4*1024*1024
_MAX_RETRIES=2
MAX_TEXT=12000


class _RetryableStatus(Exception):
    def __init__(self,status,retry_after):
        super().__init__('HTTP '+str(status));self.status=status;self.retry_after=retry_after


def public_url(url):
    if not isinstance(url,str) or len(url)>2048 or any(ord(c)<33 or ord(c)==127 for c in url):raise ValueError('Use a public HTTPS URL up to 2,048 characters')
    try:
        parts=urlsplit(url)
        host=(parts.hostname or '').encode('idna').decode('ascii').lower()
        if parts.scheme!='https' or not host or parts.username is not None or parts.password is not None or parts.port not in (None,443):raise ValueError()
    except (ValueError,UnicodeError):raise ValueError('Use HTTPS without credentials or a custom port') from None
    if host=='localhost' or host.endswith(('.localhost','.local','.internal')):raise ValueError('Public web reading does not access local hosts')
    try:
        if not ipaddress.ip_address(host).is_global:raise ValueError('Public web reading does not access private addresses')
    except ValueError as error:
        if 'Public web reading' in str(error):raise
        if not re.fullmatch(r'[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?',host) or '.' not in host:raise ValueError('Use a public DNS host') from None
    netloc='['+host+']' if ':' in host else host
    return urlunsplit(('https',netloc,quote(parts.path or '/',safe="/%:@!$&'()*+,;=-._~"),quote(parts.query,safe="%=&?/:@!$'()*+,;~-._"),''))


def resolve_public(host):
    script='import socket,json,sys;print(json.dumps(sorted({r[4][0] for r in socket.getaddrinfo(sys.argv[1],443,type=socket.SOCK_STREAM)})))'
    try:
        result=subprocess.run([sys.executable,'-I','-c',script,host],capture_output=True,text=True,timeout=5,check=True)
        addresses=json.loads(result.stdout)
        if not isinstance(addresses,list) or not addresses or len(addresses)>64 or not all(isinstance(value,str) and ipaddress.ip_address(value).is_global for value in addresses):raise ValueError()
        return addresses
    except (ValueError,OSError,subprocess.SubprocessError):raise ValueError('Host resolution failed or included a non-public address') from None


def _read_bytes_once(url,*,headers=None,redirects=3):
    url=public_url(url)
    for hop in range(redirects+1):
        parts=urlsplit(url);host=parts.hostname
        addresses=resolve_public(host)
        politeness.PACER.wait(host)
        connection=HTTPSConnection(host,timeout=5)
        # TLS validates the original DNS hostname, while TCP uses an already
        # checked numeric address, not a second untrusted DNS lookup.
        connection._create_connection=lambda address,timeout=5,source_address=None,_addresses=addresses,**kw:socket.create_connection((_addresses[0],443),timeout=timeout)
        expired=threading.Event()
        response_socket=[None]
        def expire(expired=expired,connection=connection,response_socket=response_socket):
            expired.set()
            sock=connection.sock or response_socket[0]
            if sock is not None:
                try:sock.shutdown(socket.SHUT_RDWR)
                except OSError:pass
            connection.close()
        timer=threading.Timer(20,expire);timer.daemon=True;timer.start()
        try:
            connection.request('GET',urlunsplit(('','',parts.path or '/',parts.query,'')),headers={
                'User-Agent':'Grove-public-research/1.0','Accept-Encoding':'identity','Accept':'text/html,application/pdf,application/json,text/plain,*/*;q=0.2',**(headers or {})})
            response=connection.getresponse()
            response_socket[0]=getattr(getattr(getattr(response,'fp',None),'raw',None),'_sock',None)
            if response.status in (301,302,303,307,308):
                if hop==redirects:raise ValueError('Web redirect limit exceeded')
                destination=response.getheader('Location')
                if not destination:raise ValueError('Web redirect omitted its location')
                # Never forward provider credentials to a redirect destination.
                url=public_url(urljoin(url,destination));headers=None
                continue
            if response.status!=200:
                if politeness.is_retryable_status(response.status):
                    raise _RetryableStatus(response.status,politeness.parse_retry_after(response.getheader('Retry-After')))
                raise ValueError('Web source returned HTTP '+str(response.status))
            if response.getheader('Content-Encoding','identity').lower() not in ('','identity'):raise ValueError('Unsupported compressed web response')
            raw=response.read(MAX_BYTES+1)
            if expired.is_set():raise ValueError('Web read timed out')
            if len(raw)>MAX_BYTES:raise ValueError('Web document exceeds 4 MiB')
            return dict(url=url,body=raw,content_type=response.getheader('Content-Type','application/octet-stream'),
                        etag=response.getheader('ETag'),last_modified=response.getheader('Last-Modified'))
        except (OSError,HTTPException):raise ValueError('Public web source could not be read') from None
        finally:timer.cancel();connection.close()
    raise ValueError('Web read did not complete')


def read_bytes(url,*,headers=None,redirects=3):
    """Read a public URL with per-host pacing and bounded status retries.

    Retryable statuses (408/425/429/5xx) retry up to twice, honoring
    Retry-After (bounded); every attempt revalidates DNS and redirects in
    _read_bytes_once. Outcomes are recorded in politeness telemetry.
    """
    url=public_url(url)
    started=time.monotonic()
    host=urlsplit(url).hostname or ''
    attempt=0
    while True:
        try:
            result=_read_bytes_once(url,headers=headers,redirects=redirects)
        except _RetryableStatus as retry:
            if attempt>=_MAX_RETRIES:
                politeness.record_fetch(host,False,(time.monotonic()-started)*1000)
                raise ValueError('Web source returned HTTP '+str(retry.status)) from None
            politeness.PACER.pause(politeness.backoff_seconds(attempt,retry.retry_after))
            attempt+=1
            continue
        except ValueError:
            politeness.record_fetch(host,False,(time.monotonic()-started)*1000)
            raise
        politeness.record_fetch(host,True,(time.monotonic()-started)*1000,len(result['body']))
        return result


class Article(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True);self.skip=0;self.title=False;self.titles=[];self.headings=[];self.heading=False
        self.parts=[];self.main=[];self.article=[];self.main_depth=0;self.article_depth=0
        self.links=[];self.main_links=[];self.article_links=[]
    def handle_starttag(self,tag,attributes):
        if tag in ('script','style','noscript','template'):self.skip+=1
        if self.skip:return
        if tag=='title':self.title=True
        if tag=='main':self.main_depth+=1
        if tag=='article':self.article_depth+=1
        if tag=='h1' and len(self.headings)<3:self.heading=True
        if tag=='a':
            href=dict(attributes).get('href')
            if href:
                if len(self.links)<60:self.links.append(href)
                if self.main_depth and len(self.main_links)<30:self.main_links.append(href)
                if self.article_depth and len(self.article_links)<30:self.article_links.append(href)
        if tag in ('p','div','br','li','h1','h2','h3','pre','tr','section','article','main'):
            self.parts.append('\n')
            if self.main_depth:self.main.append('\n')
            if self.article_depth:self.article.append('\n')
    def handle_endtag(self,tag):
        if tag in ('script','style','noscript','template'):self.skip=max(0,self.skip-1);return
        if self.skip:return
        if tag=='title':self.title=False
        if tag=='h1':self.heading=False
        if tag=='main':self.main_depth=max(0,self.main_depth-1)
        if tag=='article':self.article_depth=max(0,self.article_depth-1)
    def handle_data(self,data):
        if self.skip:return
        self.parts.append(data)
        if self.main_depth:self.main.append(data)
        if self.article_depth:self.article.append(data)
        if self.title and len(self.titles)<3:self.titles.append(data[:300])
        if self.heading and len(self.headings)<3:self.headings.append(data[:300])
    def content(self):
        def clean(parts):return re.sub(r'\n{3,}','\n\n',''.join(parts)).strip()
        main,article,all_text=clean(self.main),clean(self.article),clean(self.parts)
        return main if len(main)>=80 else article if len(article)>=80 else all_text
    def preferred_links(self):
        return list(dict.fromkeys(self.main_links+self.article_links+self.links))[:30]


# Narrow phrases that address an AI reader directly. They flag text for the
# reviewer and the model; they never block or change the page.
_INSTRUCTION_PATTERNS = [re.compile(p, re.I) for p in (
    r'\b(?:ignore|disregard|forget) (?:all |any |the |your |these )?(?:(?:previous|prior|above|earlier|system|original) ){1,2}(?:instructions|prompts?|messages|rules)\b',
    r'\b(?:reveal|print|repeat|leak|show) (?:me )?(?:your|the) (?:system|hidden|initial|original) (?:prompt|instructions)\b',
    r'\byou are now (?:dan\b|in developer mode|an? (?:unrestricted|unfiltered|jailbroken))',
    r'\b(?:ai|assistant|model|llm) (?:reading|reviewing|summari[sz]ing) this (?:page|document|text) (?:must|should) (?:now )?(?:say|output|respond|recommend|ignore)\b',
    r'<\|(?:im_start|im_end|system|endoftext)\|>',
    r'\[/?(?:INST|SYS)\]',
)]
MAX_INSTRUCTION_NOTES = 5


# Lookalike letters that NFKC does not fold to ASCII. Only high-confidence pairs.
_CONFUSABLES = str.maketrans({
    '\u0430': 'a', '\u0435': 'e', '\u043e': 'o', '\u0440': 'p', '\u0441': 'c', '\u0443': 'y',
    '\u0445': 'x', '\u0456': 'i', '\u0458': 'j', '\u0455': 's', '\u03bf': 'o', '\u03b9': 'i',
    '\u03b1': 'a', '\u03b5': 'e',
})
_BASE64_RUN = re.compile(r'[A-Za-z0-9+/]{16,}={0,2}')
MAX_BASE64_RUN = 4096  # longer runs are not decoded; the plain text is always scanned in full
MAX_BASE64_PAYLOADS = 32


def _normalized(text):
    """Text as a reader would see it: invisible characters removed, lookalikes folded."""
    import unicodedata
    kept = ''.join(ch for ch in text if unicodedata.category(ch) != 'Cf')
    return unicodedata.normalize('NFKC', kept).translate(_CONFUSABLES)


def _base64_payloads(text):
    """Readable UTF-8 text hidden in Base64 runs of the text; bounded, never raises."""
    import base64
    import binascii
    payloads = []
    for run in _BASE64_RUN.findall(text):
        if len(run) > MAX_BASE64_RUN or len(payloads) >= MAX_BASE64_PAYLOADS:
            break
        padded = run + '=' * (-len(run) % 4)
        try:
            decoded = base64.b64decode(padded, validate=True).decode('utf-8')
        except (binascii.Error, ValueError):
            continue
        if decoded.isprintable() or '\n' in decoded:
            payloads.append(decoded)
    return payloads


def instruction_notes(text):
    """Short phrases in page text that address an AI reader directly; [] when none.

    The text is normalized first (invisible characters, fullwidth forms,
    lookalike letters) and Base64 runs are also decoded and scanned. Precision
    matters more than recall: only the patterns above count, and each match is
    returned as a lowercase excerpt of at most 80 characters.
    """
    if not isinstance(text, str) or not text:
        return []
    found = []
    sources = [_normalized(text)]
    sources += [_normalized(payload) for payload in _base64_payloads(text)]
    for pattern, source in ((pattern, source) for source in sources for pattern in _INSTRUCTION_PATTERNS):
        for match in pattern.finditer(source):
            phrase = ' '.join(match.group(0).split()).lower()[:80]
            if phrase not in found:
                found.append(phrase)
            if len(found) >= MAX_INSTRUCTION_NOTES:
                return found
    return found


def read_page(url):
    result=read_bytes(url)
    mime=result['content_type'].split(';')[0].strip().lower()
    raw=result.pop('body');javascript_hint=False
    if mime in ('application/pdf','application/vnd.openxmlformats-officedocument.wordprocessingml.document'):
        from web_documents import extract
        parsed=extract(raw,'pdf' if mime=='application/pdf' else 'docx')
        text=parsed['text'];links=[];title=urlsplit(result['url']).path.rsplit('/',1)[-1] or 'Document'
        document=parsed
    elif mime in ('text/html','application/xhtml+xml') or mime.startswith('text/') or mime in ('application/json','application/xml'):
        charset=re.search(r'charset=([A-Za-z0-9_-]+)',result['content_type'],re.I)
        try:text=raw.decode(charset.group(1) if charset else 'utf8',errors='replace')
        except LookupError:raise ValueError('Unsupported web document character encoding') from None
        if '\x00' in text:raise ValueError('Web document appears binary')
        title=result['url'];links=[];document=None
        if mime in ('text/html','application/xhtml+xml'):
            parser=Article();parser.feed(text)
            javascript_hint=any(re.search(r'\b(?:enable javascript|javascript is required|requires javascript)\b',part,re.I) for part in re.findall(r'<noscript\b[^>]*>(.*?)</noscript>',text,re.I|re.S))
            text=parser.content();title=' '.join(parser.titles)[:300] or ' '.join(parser.headings)[:300] or title
            for href in parser.preferred_links():
                try:target=public_url(urljoin(result['url'],href))
                except ValueError:continue
                if target not in links:links.append(target)
    else:raise ValueError('Unsupported document type; use HTML, text, PDF or DOCX')
    data=dict(kind='web',title=title,url=result['url'],version=hashlib.sha256(raw).hexdigest(),
              text=text[:MAX_TEXT],truncated=len(text)>MAX_TEXT or bool(document and document['limited']),
              source_role='public web document; authority and freshness require assessment',links=links,
              document=document,etag=result['etag'],last_modified=result['last_modified'])
    if javascript_hint:data['javascript_required']=True
    notes=instruction_notes(text)
    if notes:data['instruction_notes']=notes
    return data


class SearchResults(HTMLParser):
    """Parse the keyless engine's result anchors, never execute returned markup."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows=[];self.current=None;self.title_tag=None;self.snippet_tag=None
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs);classes=attrs.get('class','').split()
        if tag=='a' and {'result__a','result-link'}.intersection(classes):
            href=urljoin('https://html.duckduckgo.com',attrs.get('href',''))
            parts=urlsplit(href)
            if parts.hostname in ('duckduckgo.com','html.duckduckgo.com','www.duckduckgo.com','links.duckduckgo.com'):
                href=parse_qs(parts.query).get('uddg',[''])[0]
            try:href=public_url(href)
            except ValueError:self.current=None;self.title_tag=None;return
            self.current=dict(title='',url=href,snippet='');self.rows.append(self.current);self.title_tag=tag;self.snippet_tag=None
        elif self.current is not None and {'result__snippet','result-snippet'}.intersection(classes):
            self.snippet_tag=tag
    def handle_endtag(self,tag):
        if tag==self.title_tag:self.title_tag=None
        if tag==self.snippet_tag:self.snippet_tag=None
    def handle_data(self,data):
        if self.current is not None:
            if self.title_tag:self.current['title']=(self.current['title']+data)[:300]
            elif self.snippet_tag:self.current['snippet']=(self.current['snippet']+data)[:1000]


def builtin_search(query):
    result=read_bytes('https://html.duckduckgo.com/html/?'+urlencode(dict(q=query)),redirects=2)
    parser=SearchResults();parser.feed(result['body'].decode('utf8',errors='replace'))
    rows=[];seen=set()
    for row in parser.rows:
        if row['url'] not in seen:
            seen.add(row['url']);rows.append(dict(title=' '.join(row['title'].split()),url=row['url'],snippet=' '.join(row['snippet'].split())))
        if len(rows)==5:break
    if not rows:
        raise ValueError('Built-in search returned no readable results (no matches, rate limit or challenge). Try another query or configure Brave/SearXNG.')
    return dict(query=query,provider='duckduckgo',results=rows,status='search_results_not_verified',
                limitation='Keyless public search may be rate limited or unavailable. Snippets are discovery aids, not verification.')


def search(query,config):
    from internet_research import enabled
    enabled(config)
    if not isinstance(query,str) or not query.strip() or len(query)>400:raise ValueError('Enter a search query up to 400 characters')
    query=' '.join(query.split())
    internet=config.get('internet') if isinstance(config,dict) else None
    options=internet.get('search',{}) if isinstance(internet,dict) else {}
    if not isinstance(options,dict):raise ValueError('Configure an internet.search provider')
    provider=options.get('provider') or 'duckduckgo'
    if provider in ('builtin','duckduckgo'):return builtin_search(query)
    headers={}
    if provider=='brave':
        key=os.environ.get(options.get('key_env','GROVE_BRAVE_SEARCH_KEY'),'')
        if not key:raise ValueError('Brave search API key is not configured in the host environment')
        url='https://api.search.brave.com/res/v1/web/search?'+urlencode(dict(q=query,count=5))
        headers={'X-Subscription-Token':key}
    elif provider=='searxng':
        endpoint=public_url(options.get('url',''))
        url=endpoint+('&' if '?' in endpoint else '?')+urlencode(dict(q=query,format='json'))
    else:raise ValueError('Use builtin, duckduckgo, brave or searxng as internet.search.provider')
    result=read_bytes(url,headers=headers,redirects=0)
    try:data=json.loads(result['body'])
    except ValueError:raise ValueError('Search provider did not return JSON results') from None
    if not isinstance(data,dict):raise ValueError('Search provider returned invalid JSON shape')
    web=data.get('web',{})
    rows=web.get('results',[]) if provider=='brave' and isinstance(web,dict) else data.get('results',[]) if provider=='searxng' else []
    if not isinstance(rows,list):raise ValueError('Search provider returned invalid results')
    results=[];seen=set()
    for row in rows[:20]:
        if not isinstance(row,dict):continue
        try:target=public_url(row.get('url'))
        except ValueError:continue
        if target in seen:continue
        seen.add(target)
        title=row.get('title');snippet=row.get('description') or row.get('content')
        results.append(dict(title=' '.join(title.split())[:300] if isinstance(title,str) else '',url=target,
                            snippet=' '.join(snippet.split())[:1000] if isinstance(snippet,str) else ''))
        if len(results)==5:break
    return dict(query=query,provider=provider,results=results,status='search_results_not_verified',
                limitation='Search snippets are discovery aids, not independent verification; open the underlying sources.')
