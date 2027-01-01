"""Owner-operated autonomy diagnostics and exact-scope maintenance approvals.

This CLI is not exposed as a model tool or worker administration endpoint.
"""
import argparse
import json
from pathlib import Path
import re
import time

from autonomy_store import Store


def resolve_dispatch(root, identifier, resolution):
    if not re.fullmatch('[a-f0-9]{32}', identifier) or resolution not in ('done','abandoned'):
        raise ValueError('Use an exact recorded job ID and done/abandoned resolution')
    store=Store(root)
    from autonomy_store import dispatch_lock
    record=store.get('dispatch',identifier)
    if record is None:raise ValueError('No unresolved dispatch with that ID')
    with dispatch_lock(root,record['worker']):
        record=store.get('dispatch',identifier)
        if record is None or record['state'] not in ('unknown','submitting','queued','running'):
            raise ValueError('No unresolved dispatch with that ID')
        updated=dict(record,state=resolution,owner_resolved=True,updated=time.time())
        if not store.compare_and_put('dispatch',identifier,record,updated):
            raise ValueError('Dispatch changed during owner resolution; inspect it again')
        return dict(job_id=identifier,**updated)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state',type=Path,default=Path('grove-data/improvement'))
    parser.add_argument('--settings',type=Path,default=Path(__file__).resolve().parent/'settings.json')
    commands=parser.add_subparsers(dest='command',required=True)
    for name in ('preflight','reconcile'):
        command=commands.add_parser(name)
        command.add_argument('--inventory',type=Path,default=Path('cluster.json'))
    commands.add_parser('heartbeats')
    commands.add_parser('regressions')
    commands.add_parser('skills',help='Read fixed and learned advisory skills without model calls')
    host=commands.add_parser('host',help='Owner-run host status, service restart or fast-forward update (fixed commands, no shell)')
    host.add_argument('host_action',choices=['status','restart','update'])
    skill_review=commands.add_parser('review-skill',help='Owner approval, rejection or disablement of a learned advisory skill')
    skill_review.add_argument('skill_id')
    skill_review.add_argument('--decision',choices=['approve','reject','disable','remove'],required=True)
    skill_suggest=commands.add_parser('suggest-skill',help='Explicitly ask a configured model for one evidence-backed advisory skill')
    skill_suggest.add_argument('--model',required=True)
    review=commands.add_parser('review-candidate')
    review.add_argument('experiment_id')
    review.add_argument('--decision',choices=['accepted','rejected'],required=True)
    proposal=commands.add_parser('propose-candidate',help='Prepare a verified patch or explicitly publish a draft GitHub PR')
    proposal.add_argument('experiment_id')
    proposal.add_argument('--source',type=Path,default=Path(__file__).resolve().parent)
    proposal.add_argument('--publish',action='store_true',help='Explicitly push a candidate branch and open a draft PR; never merges')
    proposal.add_argument('--repository',help='Explicit GitHub OWNER/REPO; required for --publish')
    proposal.add_argument('--base',default='main',help='Existing GitHub base branch (default: main)')
    approve=commands.add_parser('approve-cache-eviction')
    approve.add_argument('--key',action='append',required=True)
    approve.add_argument('--start',type=float,required=True,help='UTC Unix timestamp')
    approve.add_argument('--end',type=float,required=True,help='UTC Unix timestamp; at most one hour later')
    execute=commands.add_parser('run-maintenance')
    execute.add_argument('approval_id')
    resolve=commands.add_parser('resolve-job')
    resolve.add_argument('job_id')
    resolve.add_argument('--resolution',choices=['done','abandoned'],required=True)
    resolve.add_argument('--confirm-worker-stopped',action='store_true',required=True,
                         help='Owner confirms no duplicate or still-running work will be created')
    worker_resolve=commands.add_parser('resolve-worker-job')
    worker_resolve.add_argument('job_id')
    worker_resolve.add_argument('--confirm-worker-stopped',action='store_true',required=True)
    args=parser.parse_args()
    try:
        if args.command in ('preflight','reconcile'):
            from cluster_client import Cluster
            cluster=Cluster(args.inventory,args.state)
            if args.command=='preflight':
                from worker_preflight import inspect_cluster
                result=inspect_cluster(cluster)
            else:
                result=cluster.reconcile()
        elif args.command=='heartbeats':
            from worker_monitor import snapshot
            result=snapshot(Store(args.state))
        elif args.command=='regressions':
            result=Store(args.state).rows('regression')
        elif args.command=='skills':
            from coding_skills import catalog
            from reasoning_skills import catalog as reasoning_catalog
            from writing_skills import catalog as writing_catalog
            from research_skills import catalog as research_catalog
            from self_maintenance_skills import catalog as maintenance_catalog
            from skill_growth import snapshot
            result=dict(snapshot(args.state),catalog=catalog(),reasoning_catalog=reasoning_catalog(),writing_catalog=writing_catalog(),research_catalog=research_catalog(),self_maintenance_catalog=maintenance_catalog())
        elif args.command=='review-skill':
            from skill_growth import review as review_skill
            result=review_skill(args.state,args.skill_id,args.decision)
        elif args.command=='suggest-skill':
            from dashboard_skills import handle_skills
            from growth_benchmark import _configured
            bot,_=_configured(args.model,args.settings,args.state)
            try:result=handle_skills(dict(action='skillSuggest',model=args.model),args.state,bot)
            finally:bot.release_engine()
        elif args.command=='review-candidate':
            if not re.fullmatch(r'\d{4}-\d{2}-\d{2}-[a-f0-9]{12}',args.experiment_id):
                raise ValueError('Use an exact experiment folder ID')
            folder=args.state/args.experiment_id
            if folder.is_symlink() or not (folder/'report.json').is_file():
                raise ValueError('Experiment report not found')
            result=dict(decision=args.decision,reviewed=time.time(),deployment='not performed')
            Store(args.state).put('owner-review',args.experiment_id,result)
        elif args.command=='propose-candidate':
            from autonomy_proposals import prepare_candidate, publish_candidate
            if args.publish:
                if not args.repository:
                    raise ValueError('--publish requires an explicit --repository OWNER/REPO.')
                result=publish_candidate(args.source,args.state,args.experiment_id,base=args.base,repository=args.repository)
            else:
                result=prepare_candidate(args.source,args.state,args.experiment_id)
        elif args.command=='resolve-worker-job':
            from worker_queue import resolve_worker_job
            result=resolve_worker_job(args.state,args.job_id)
        elif args.command=='approve-cache-eviction':
            from autonomy_runtime import approve_maintenance
            result=dict(approval_id=approve_maintenance(args.state,args.key,args.start,args.end))
        elif args.command=='run-maintenance':
            from autonomy_runtime import run_maintenance
            result=dict(removed=run_maintenance(args.state,args.approval_id))
        elif args.command=='host':
            from host_actions import run_host_action
            result=run_host_action(args.host_action,Path(__file__).resolve().parent)
        else:
            result=resolve_dispatch(args.state,args.job_id,args.resolution)
        print(json.dumps(result,indent=2))
    except (OSError,ValueError) as error:
        parser.exit(1,str(error)+'\n')


if __name__=='__main__':main()
