"""Local, owner-operated advisory skill review; never model or worker authority."""
import json
from pathlib import Path

SKILL_ACTIONS = frozenset(('skillInfo','skillReview','skillSuggest','toolInfo','toolRevoke'))


def handle_skills(req, root, bot, preview=False):
    from skill_growth import evidence, review, snapshot, suggest
    if preview:
        raise ValueError('Skill growth and owner review are local-only in shared preview.')
    action=req['action']
    if action=='skillInfo':
        from coding_skills import catalog
        from reasoning_skills import catalog as reasoning_catalog
        from writing_skills import catalog as writing_catalog
        from research_skills import catalog as research_catalog
        from self_maintenance_skills import catalog as maintenance_catalog
        return dict(snapshot(root),catalog=catalog(),reasoning_catalog=reasoning_catalog(),writing_catalog=writing_catalog(),research_catalog=research_catalog(),self_maintenance_catalog=maintenance_catalog())
    if action=='skillReview':return dict(skill=review(root,req['skill'],req['decision']))
    if action=='toolInfo':
        from tool_growth import snapshot as tool_snapshot
        return tool_snapshot(root)
    if action=='toolRevoke':
        from tool_growth import revoke
        return dict(tool=revoke(root,req['tool']))
    if action!='skillSuggest':raise ValueError('Unknown skill action.')
    path=Path(root)/'latest.json'
    if path.is_symlink():raise ValueError('Latest experiment report must not be a symlink.')
    try:
        with path.open('rb') as stream:raw=stream.read(1024*1024+1)
    except FileNotFoundError:raise ValueError('No recorded experiment evidence is available for skill suggestions.') from None
    if len(raw)>1024*1024:raise ValueError('The latest experiment report is too large to inspect.')
    report=json.loads(raw)
    if not isinstance(report,dict):raise ValueError('The latest experiment report is invalid.')
    data=evidence(report)
    if not data.get('signals'):raise ValueError('No recorded failure pattern is available for a skill suggestion.')
    return dict(skill=suggest(root,bot,req['model'],data))
