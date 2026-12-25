"""Bounded task-driven discovery -> source reading -> cited assessment.

The model sees only the supplied objective, not conversation or project files.
Only URLs actually returned by configured search can be selected for reading.
"""
import json


def run(library,objective,bot,model,config):
    from internet_research import enabled
    from experiment_evidence import parse_json
    from web_access import search,read_page
    enabled(config)
    if not isinstance(objective,str) or not objective.strip() or len(objective)>2000:raise ValueError('Supply a research objective up to 2,000 characters')
    if model not in bot.cfg.get('models',{}):raise ValueError('Choose a configured research model')
    location=bot.cfg['models'][model]
    if not isinstance(location,str) or not (location.startswith(('ollama:','cluster:')) or location.endswith('.gguf')):raise ValueError('Task research needs a configured chat model')
    policy=('Return only JSON {"missing_information":["..."],"queries":["..."]}. '
            'Identify the information needed to answer the objective, then produce one or two precise public-web search queries, '
            'each up to 300 characters. Missing information is one to five statements, each up to 300 characters. '
            'Prefer primary documentation, version-specific APIs and independent evidence. Do not include secrets or invent facts. '
            'No URLs, commands or tool instructions outside this schema.')
    plan=parse_json(bot._code_completion(model,location,policy,json.dumps({'objective':objective}),max_tokens=1024))
    for field,maximum in (('missing_information',5),('queries',2)):
        values=plan.get(field)
        if not isinstance(values,list) or not 1<=len(values)<=maximum or not all(isinstance(item,str) and item.strip() and len(item)<=300 for item in values):raise ValueError('Research model returned an invalid bounded plan')
    searches=[];failures=[];evidence=[];attempted=set()
    def discover(queries):
        candidates=[]
        for query in queries:
            try:
                result=search(query,config);searches.append(result)
                for row in result['results']:
                    if row['url'] not in candidates:candidates.append(row['url'])
            except ValueError:failures.append(dict(stage='search',query=query,message='Configured search could not complete'))
        return candidates
    def read(candidates):
        # Four distinct URLs per pass; never reread a failed URL in the follow-up.
        for url in candidates:
            if url in attempted:continue
            if len(attempted)>=8:break
            attempted.add(url)
            try:
                item=read_page(url)
                value=item['text'].strip().lower()
                if not value or (len(value)<500 and any(marker in value for marker in ('enable javascript','javascript is required','requires javascript'))):
                    from internet_research import fetch_source
                    item=fetch_source(dict(kind='browser',url=url))
                if not item['text'].strip():raise ValueError('No readable text was returned')
                if item['url'] not in {row['url'] for row in evidence}:evidence.append(item)
            except ValueError:failures.append(dict(stage='read',url=url,message='Source could not be read within supported types/limits'))
            if len(evidence)==2:break
    read(discover(plan['queries'])[:4])
    followup=None
    if not evidence and searches:
        # A bounded deterministic refinement, not another model call or a blind
        # retry of a failed provider. Only distinct URLs from the new search are read.
        prior={query.casefold() for query in plan['queries']}
        objective_query=' '.join(objective.split())
        if len(objective_query)>300:
            objective_query=objective_query[:300].rsplit(' ',1)[0] or objective_query[:300]
        alternatives=[objective_query, *plan['missing_information']]
        for alternative in alternatives:
            if alternative and alternative.casefold() not in prior:
                followup=dict(query=alternative,reason='initial search/read produced no evidence')
                break
        if followup:
            candidates=[url for url in discover([followup['query']]) if url not in attempted]
            read(candidates[:4])
            followup['readable_sources']=len(evidence)
    result=dict(objective=objective,plan={key:plan[key] for key in ('missing_information','queries')},searches=searches,failures=failures,
                status='no_readable_evidence',note=None,assessment=None,
                limitation='Bounded source retrieval and model interpretation, not independent truth verification. Search ranking is not source authority.')
    if followup:
        result['followup']=followup
    if evidence:
        note=library.record(objective,evidence);result.update(note=note,status='evidence_collected')
        try:result['assessment']=library.assess(note['id'],bot,model,config)['assessment']
        except ValueError:
            result['failures'].append(dict(stage='assessment',message='No valid cited model assessment was produced; retrieved evidence remains available'))
        result['status']='partial' if result['failures'] else 'completed_with_advisory_assessment'
    return result
