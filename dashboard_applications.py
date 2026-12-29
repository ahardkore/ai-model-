"""Application-creation actions, separate from live-project editing/deployment."""
import base64
from application_projects import ApplicationProjects

APPLICATION_ACTIONS=frozenset({'appResearchBuild','appAttachResearch','appQuality','appReview','appPlan','appChange','appHistory','appRestore','appList','appCreate','appOpen','appGenerate','appScaffold','appSave','appTest','appRepair','appExport','appInspect','appTools'})


def handle(req,*,root,bot,preview=False):
    if preview:raise ValueError('Application creation is local-only, unavailable in shared preview')
    projects=ApplicationProjects(root,req['session'])
    action=req['action']
    identifier=req.get('application')
    if action=='appResearchBuild':
        if not isinstance(req.get('revision'),str) or projects.get(identifier)['revision']!=req['revision']:raise ValueError('Reload the current project before research/build')
        from internet_research import ResearchLibrary
        from research_tasks import run
        library=ResearchLibrary(root,req['session'])
        result=run(library,req.get('question'),bot,req.get('model'),bot.cfg)
        if not result['note']:return dict(research=result,continued=False,project=projects.get(identifier))
        projects.attach_research(identifier,[result['note']['id']],library)
        try:
            data=projects.generate(identifier,bot,req.get('model'),expected_revision=req['revision'])
            return dict(project=data,research=result,continued=True)
        except ValueError as error:
            return dict(project=projects.get(identifier),research=result,continued=False,implementation_error=str(error))
    if action=='appTools':
        from rea_tools import availability
        from code_runner import available
        ready,detail=available()
        return dict(rea=availability(root/'improvement'),tests=dict(available=ready,detail=detail),
                    message='Applications are created in separate development revisions. Nothing is installed, launched or deployed automatically.')
    if action=='appList':return projects.list()
    if action=='appPlan':
        from application_planning import propose
        return dict(plan=propose(bot,req.get('model'),req.get('kind'),req.get('description')))
    if action=='appCreate':return dict(project=projects.create(req.get('kind'),req.get('description'),req.get('paths'),req.get('plan')))
    if action=='appChange':
        if not isinstance(req.get('revision'),str) or not req['revision']:raise ValueError('Reload the current revision before requesting a change')
        if not isinstance(req.get('instruction'),str) or not req['instruction'].strip():raise ValueError('Describe the requested change')
        if not isinstance(req.get('paths'),list) or not req['paths']:raise ValueError('Select the files to change')
        return dict(project=projects.generate(identifier,bot,req.get('model'),req['instruction'],expected_revision=req['revision'],targets=req['paths']))
    if action=='appOpen':
        data=projects.get(identifier)
        return dict(project=data,files=projects.files(identifier,data),dependencies=projects.dependencies(identifier,data),history=projects.history(identifier),quality=projects.quality(identifier,data))
    if action in ('appGenerate','appScaffold'):
        return dict(project=projects.generate(identifier,bot if action=='appGenerate' else None,req.get('model'),req.get('instruction','')))
    if action=='appSave':
        revision=req.get('revision')
        if not isinstance(revision,str) or not revision:raise ValueError('Reload the generated revision before saving edits')
        changes=req.get('files')
        if not isinstance(changes,dict) or not changes:raise ValueError('Provide at least one edited application file')
        return dict(project=projects.generate(identifier,expected_revision=revision,changes=changes))
    if action=='appAttachResearch':
        from internet_research import ResearchLibrary
        return dict(project=projects.attach_research(identifier,req.get('research_ids'),ResearchLibrary(root,req['session'])))
    if action=='appQuality':return dict(quality=projects.quality(identifier))
    if action=='appReview':return dict(review=projects.review(identifier,bot,req.get('model')))
    if action=='appHistory':return projects.history(identifier)
    if action=='appRestore':return dict(project=projects.restore(identifier,req.get('revision'),req.get('current_revision')))
    if action=='appTest':return dict(project=projects.test(identifier))
    if action=='appRepair':return dict(project=projects.repair(identifier,bot,req.get('model')))
    if action=='appInspect':return dict(inspection=projects.inspect(identifier,req.get('path')))
    if action=='appExport':return dict(filename='grove-app-'+identifier+'.zip',base64=base64.b64encode(projects.export(identifier)).decode('ascii'))
    raise ValueError('Unknown application action')
