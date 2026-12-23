"""Create, resume, generate, test and export separate development applications."""
import argparse
import json
from pathlib import Path

from application_projects import ApplicationProjects


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state',type=Path,default=Path('grove-data'))
    parser.add_argument('--session',default='default')
    commands=parser.add_subparsers(dest='command',required=True)
    create=commands.add_parser('create')
    create.add_argument('kind',choices=('cli','web','utility'))
    create.add_argument('description')
    create.add_argument('--path',action='append',dest='paths')
    create.add_argument('--plan-file',type=Path)
    plan=commands.add_parser('plan')
    plan.add_argument('kind',choices=('cli','web','utility'))
    plan.add_argument('description')
    plan.add_argument('--model',required=True)
    plan.add_argument('--settings',type=Path,default=Path('settings.json'))
    commands.add_parser('list')
    for name in ('open','scaffold','generate','test','repair','export','inspect','history','restore','edit','change','quality','review'):
        command=commands.add_parser(name)
        command.add_argument('application')
        if name in ('generate','repair','change','review'):
            command.add_argument('--model',required=True)
            command.add_argument('--settings',type=Path,default=Path('settings.json'))
        if name=='export':command.add_argument('--output',type=Path,required=True)
        if name=='inspect':command.add_argument('path')
        if name=='restore':
            command.add_argument('revision')
            command.add_argument('--current-revision',required=True)
        if name=='change':
            command.add_argument('--instruction',required=True)
            command.add_argument('--path',action='append',required=True,dest='targets')
            command.add_argument('--current-revision',required=True)
        if name=='edit':
            command.add_argument('--changes',type=Path,required=True)
            command.add_argument('--current-revision',required=True)
    args=parser.parse_args()
    projects=ApplicationProjects(args.state,args.session)
    bot=None
    try:
        if args.command in ('generate','repair','plan','change','review'):
            from assistant import Assistant
            with args.settings.open(encoding='utf8') as stream:config=json.load(stream)
            bot=Assistant(config,str(args.state/'application-assistant.db'))
        if args.command=='create':
            plan=None
            if args.plan_file:
                with args.plan_file.open('rb') as stream:raw=stream.read(65537)
                if len(raw)>65536:raise ValueError('Plan file exceeds 64 KiB')
                plan=json.loads(raw)
                if isinstance(plan,dict) and 'plan' in plan:plan=plan['plan']
            result=projects.create(args.kind,args.description,args.paths,plan)
        elif args.command=='plan':
            from application_planning import propose
            result=dict(plan=propose(bot,args.model,args.kind,args.description))
        elif args.command=='change':
            result=projects.generate(args.application,bot,args.model,args.instruction,expected_revision=args.current_revision,targets=args.targets)
        elif args.command=='list':result=projects.list()
        elif args.command=='open':
            data=projects.get(args.application)
            result=dict(project=data,files=projects.files(args.application,data),dependencies=projects.dependencies(args.application,data),history=projects.history(args.application),quality=projects.quality(args.application,data))
        elif args.command in ('generate','scaffold'):result=projects.generate(args.application,bot,getattr(args,'model',None))
        elif args.command=='quality':result=projects.quality(args.application)
        elif args.command=='review':result=projects.review(args.application,bot,args.model)
        elif args.command=='history':result=projects.history(args.application)
        elif args.command=='restore':result=projects.restore(args.application,args.revision,args.current_revision)
        elif args.command=='edit':
            with args.changes.open('rb') as stream:raw=stream.read(2*1024*1024+1)
            if len(raw)>2*1024*1024:raise ValueError('Changes document exceeds 2 MiB')
            result=projects.generate(args.application,expected_revision=args.current_revision,changes=json.loads(raw))
        elif args.command=='test':result=projects.test(args.application)
        elif args.command=='repair':result=projects.repair(args.application,bot,args.model)
        elif args.command=='inspect':result=projects.inspect(args.application,args.path)
        elif args.command=='export':
            with args.output.open('xb') as stream:stream.write(projects.export(args.application))
            result=dict(output=str(args.output))
        print(json.dumps(result,indent=2,ensure_ascii=True))
    except (ValueError,OSError) as error:parser.exit(1,str(error)+'\n')
    finally:
        if bot is not None:bot.release_engine()


if __name__=='__main__':main()
