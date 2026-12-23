"""Internet evidence actions shared by general research and application context."""
RESEARCH_ACTIONS=frozenset({'researchSearch','researchBrowser','researchTask','researchCollect','researchRead','researchList','researchAssess'})


def handle(req,*,root,bot,preview=False):
    if preview:raise ValueError('Persistent research is local-only, unavailable in shared preview')
    from internet_research import ResearchLibrary
    library=ResearchLibrary(root,req['session'])
    if req['action']=='researchSearch':
        from web_access import search
        return search(req.get('query'),bot.cfg)
    if req['action']=='researchBrowser':
        from internet_research import enabled
        enabled(bot.cfg)
        from browser_access import automate
        return dict(browser=automate(req.get('url'),req.get('actions'),local=req.get('local',False)))
    if req['action']=='researchTask':
        from research_tasks import run
        return run(library,req.get('question'),bot,req.get('model'),bot.cfg)
    if req['action']=='researchCollect':return dict(note=library.collect(req.get('question'),req.get('sources'),bot.cfg))
    if req['action']=='researchRead':return dict(note=library.get(req.get('research')))
    if req['action']=='researchList':return library.list()
    if req['action']=='researchAssess':return library.assess(req.get('research'),bot,req.get('model'),bot.cfg)
    raise ValueError('Unknown research action')
