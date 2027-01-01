"""Bounded task-driven discovery -> source reading -> cited assessment.

The model sees only the supplied objective, not conversation or project files.
Only URLs actually returned by configured search can be selected for reading.
"""
import json
import re
from urllib.parse import urlsplit


def _failure(stage,error):
    message=str(error).casefold()
    if stage=='search':
        if 'key' in message and 'not configured' in message:return 'provider_not_configured','Search provider is not configured; check host settings.'
        if 'no readable results' in message:return 'no_search_results','Search returned no readable results (no matches, rate limit or challenge).'
        return 'search_unavailable','Configured search could not complete'
    http=re.search(r'\bhttp (\d{3})\b',message)
    if http:
        code=int(http[1])
        if code in (401,403):return 'access_denied',f'Source access denied (HTTP {code}); authenticated access is not used.'
        if code in (404,410):return 'not_found',f'Source not found (HTTP {code}).'
        if code==429:return 'rate_limited','Source rate limited (HTTP 429).'
        if code>=500:return 'source_unavailable',f'Source temporarily unavailable (HTTP {code}).'
    if isinstance(error,TimeoutError) or 'timed out' in message or 'timeout' in message:return 'timeout','Source timed out within Grove’s read limit.'
    if '4 mib' in message:return 'size_limit','Source exceeded Grove’s 4 MiB limit.'
    if 'unsupported' in message:return 'unsupported','Unsupported document type or encoding; use supported public sources.'
    if 'redirect' in message:return 'redirect','Source redirect was unsafe or exceeded the limit.'
    if 'private' in message or 'public dns' in message or 'resolution' in message:return 'address','Source URL or DNS was not permitted or could not be resolved.'
    if 'no readable text' in message:return 'empty','No readable text was returned.'
    return 'read_unavailable','Source could not be read within supported types/limits'


def _unsafe_query(query):
    return bool(re.search(r'(?:https?|file)://|javascript:|(?:^|;|&&|\|\|)\s*(?:(?:sudo|bash|powershell)\s+(?:rm|apt|chmod|chown|curl|wget)|(?:wget|curl)\s+-[a-z]|rm\s+-[rf])',query,re.I))


def _rank(url,metadata,objective,queries):
    from evidence_retrieval import matches,terms
    text=' '.join((metadata.get('title',''),metadata.get('snippet',''),urlsplit(url).path))
    coverage=len(matches(terms(objective),text)[0])
    query_coverage=len(matches(list(dict.fromkeys(word for query in queries for word in terms(query))),text)[0])
    primary=bool(re.search(r'\b(?:docs?|documentation|reference|manual|specification|api)\b',text,re.I))
    return (-coverage,-query_coverage,-int(primary),metadata.get('order',0))


def run(library,objective,bot,model,config):
    from internet_research import enabled
    from experiment_evidence import parse_json
    from web_access import search,read_page,public_url
    from reasoning_skills import contextual as reasoning_focus
    from research_skills import contextual as research_focus
    enabled(config)
    if not isinstance(objective,str) or not objective.strip() or len(objective)>2000:raise ValueError('Supply a research objective up to 2,000 characters')
    if model not in bot.cfg.get('models',{}):raise ValueError('Choose a configured research model')
    location=bot.cfg['models'][model]
    if not isinstance(location,str) or not (location.startswith(('ollama:','cluster:','lamq:')) or location.endswith('.gguf')):raise ValueError('Task research needs a configured chat model')
    policy=('Return only JSON {"missing_information":["..."],"queries":["..."]}. '
            'Identify the information needed to answer the objective, then produce one or two precise public-web search queries, '
            'each up to 300 characters. Missing information is one to five statements, each up to 300 characters. '
            'Prefer primary documentation, version-specific APIs and independent evidence. Do not include secrets or invent facts. '
            'No URLs, commands or tool instructions outside this schema. '+reasoning_focus(objective,'research')+' '+research_focus(objective))
    plan=parse_json(bot._code_completion(model,location,policy,json.dumps({'objective':objective}),max_tokens=1024))
    for field,maximum in (('missing_information',5),('queries',2)):
        values=plan.get(field)
        if not isinstance(values,list) or not 1<=len(values)<=maximum or not all(isinstance(item,str) and item.strip() and len(item)<=300 for item in values):raise ValueError('Research model returned an invalid bounded plan')
        if field=='queries' and any(_unsafe_query(item) for item in values):raise ValueError('Research queries cannot contain URLs or commands; use explicit source collection for a known URL')
        unique={}
        for item in values:unique.setdefault(' '.join(item.split()).casefold(),' '.join(item.split()))
        plan[field]=list(unique.values())
    searches=[];failures=[];evidence=[];attempted=set();metadata={};order=0
    def discover(queries):
        nonlocal order
        candidates=[]
        for query in queries:
            try:
                result=search(query,config)
                if not isinstance(result,dict) or not isinstance(result.get('results'),list):raise ValueError('Search provider returned invalid results')
                searches.append(result)
                for row in result['results'][:10]:
                    if not isinstance(row,dict):continue
                    try:url=public_url(row.get('url'))
                    except ValueError:continue
                    if url not in candidates:candidates.append(url)
                    if url not in metadata:metadata[url]=dict(title='',snippet='',order=order)
                    for field in ('title','snippet'):
                        value=row.get(field)
                        if isinstance(value,str) and not metadata[url][field]:metadata[url][field]=value[:1000]
                    order+=1
            except (ValueError,OSError,RuntimeError) as error:
                reason,message=_failure('search',error)
                failures.append(dict(stage='search',query=query,message=message,reason=reason))
        return sorted(candidates,key=lambda url:_rank(url,metadata[url],objective,queries))
    def read(candidates):
        # Four distinct URLs per pass; never reread a failed URL in the follow-up.
        for url in candidates:
            if url in attempted:continue
            if len(attempted)>=8:break
            attempted.add(url)
            try:
                item=read_page(url)
                if not isinstance(item,dict) or not isinstance(item.get('text'),str):raise ValueError('No readable text was returned')
                value=item['text'].strip().lower()
                if not value or item.get('javascript_required') is True or (len(value)<500 and any(marker in value for marker in ('enable javascript','javascript is required','requires javascript'))):
                    from internet_research import fetch_source
                    item=fetch_source(dict(kind='browser',url=url))
                if not isinstance(item,dict) or not isinstance(item.get('text'),str) or not item['text'].strip():raise ValueError('No readable text was returned')
                final=public_url(item.get('url'))
                if final not in {row['url'] for row in evidence}:evidence.append(dict(item,url=final))
            except (ValueError,OSError,RuntimeError) as error:
                reason,message=_failure('read',error)
                failures.append(dict(stage='read',url=url,message=message,reason=reason))
            if len(evidence)>=3:break
    read(discover(plan['queries'])[:4])
    followup=None
    if len(evidence)<2 and searches:
        # Bounded deterministic refinement for absent/limited evidence; no model
        # call or blind retry of a failed provider. Never reread a failed URL.
        prior={query.casefold() for query in plan['queries']}
        objective_query=' '.join(objective.split())
        if len(objective_query)>300:
            objective_query=objective_query[:300].rsplit(' ',1)[0] or objective_query[:300]
        alternatives=[objective_query, *plan['missing_information']]
        for alternative in alternatives:
            if alternative and alternative.casefold() not in prior and not _unsafe_query(alternative):
                followup=dict(query=alternative,reason='initial search/read produced no evidence' if not evidence else 'initial search/read produced only one source; seek corroboration')
                break
        if followup:
            candidates=[url for url in discover([followup['query']]) if url not in attempted]
            read(candidates[:4])
            followup['readable_sources']=len(evidence)
    result=dict(objective=objective,plan={key:plan[key] for key in ('missing_information','queries')},searches=searches,failures=failures,
                status='no_readable_evidence',note=None,assessment=None,readable_sources=len(evidence),
                source_hosts=sorted({urlsplit(row['url']).hostname for row in evidence}),
                limitation='Bounded source retrieval and model interpretation, not independent truth verification. Search ranking is not source authority; distinct hosts do not prove independent authorship.')
    if followup:result['followup']=followup
    if evidence:
        note=library.record(objective,evidence);result.update(note=note,status='evidence_collected')
        try:result['assessment']=library.assess(note['id'],bot,model,config)['assessment']
        except (ValueError,OSError,RuntimeError):
            result['failures'].append(dict(stage='assessment',message='No valid cited model assessment was produced; retrieved evidence remains available',reason='assessment_unavailable'))
        result['status']='partial' if result['failures'] else 'completed_with_advisory_assessment'
    return result
