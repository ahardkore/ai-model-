"""Owner-managed, persistent idle goals. No model-selected commands or paths."""
import json
import file_locks as fcntl
from contextlib import contextmanager
from pathlib import Path
import re
from cluster_setup import private_json
from improvement_planner import task_id


MAX_REVISION=2**53-1


class SettingsConflict(ValueError):
    pass


@contextmanager
def _settings_lock(root):
    root=Path(root)
    root.mkdir(parents=True,exist_ok=True,mode=0o700)
    with (root/'autonomy-settings.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        yield root


def defaults(plan):
    return dict(revision=0,enabled=True,idle_seconds=300,daily_runs=3,
                budgets=dict(runtime_seconds=3600,model_calls=24,storage_bytes=268435456,workers=1),
                goals=[dict(id='goal-'+str(i+1),text=task['goal'][:1200],task_id=task_id(task),priority=3,enabled=True,criteria='',depends_on=[],completed=False)
                       for i,task in enumerate(plan['tasks'])])


def validate(data,plan):
    if not isinstance(data,dict):raise ValueError('Settings must be an object')
    revision=data.get('revision',0)
    if type(revision) is not int or not 0<=revision<=MAX_REVISION:raise ValueError('Invalid settings revision')
    if type(data.get('enabled')) is not bool:raise ValueError('enabled must be true or false')
    for key,low,high in [('idle_seconds',60,86400),('daily_runs',1,24)]:
        if type(data.get(key)) is not int or not low<=data[key]<=high:
            raise ValueError(key+' is outside its supported range')
    budgets=data.get('budgets',defaults(plan)['budgets'])
    if not isinstance(budgets,dict):raise ValueError('Budgets must be an object')
    for key,low,high in [('runtime_seconds',300,86400),('model_calls',1,500),
                         ('storage_bytes',8388608,10737418240),('workers',1,1)]:
        if type(budgets.get(key)) is not int or not low<=budgets[key]<=high:
            raise ValueError('Invalid budget: '+key)
    goals=data.get('goals')
    if not isinstance(goals,list) or not 1<=len(goals)<=30:raise ValueError('Keep 1–30 persistent goals')
    tasks={task_id(task) for task in plan['tasks']}
    seen=set();clean=[]
    for goal in goals:
        if not isinstance(goal,dict):raise ValueError('Invalid goal')
        identifier=goal.get('id')
        if not isinstance(identifier,str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,60}',identifier) or identifier in seen:
            raise ValueError('Goal IDs must be unique short identifiers')
        seen.add(identifier)
        text=goal.get('text')
        if not isinstance(text,str) or not text.strip() or len(text)>1200:raise ValueError('Goal text must be 1–1200 characters')
        if goal.get('task_id') not in tasks:raise ValueError('Choose an existing scoped task for each goal')
        if type(goal.get('priority')) is not int or not 1<=goal['priority']<=5:raise ValueError('Priority must be 1–5')
        if type(goal.get('enabled')) is not bool:raise ValueError('Goal enabled must be true or false')
        criteria=goal.get('criteria','')
        dependencies=goal.get('depends_on',[])
        completed=goal.get('completed',False)
        if not isinstance(criteria,str) or len(criteria)>1200:raise ValueError('Acceptance criteria must be up to 1200 characters')
        if not isinstance(dependencies,list) or len(dependencies)>30 or not all(isinstance(item,str) for item in dependencies):
            raise ValueError('Dependencies must be a list of goal IDs')
        if len(set(dependencies))!=len(dependencies) or identifier in dependencies:raise ValueError('Invalid goal dependencies')
        if type(completed) is not bool:raise ValueError('Completion must be an owner-set boolean')
        clean.append(dict(id=identifier,text=text.strip(),task_id=goal['task_id'],priority=goal['priority'],
                          enabled=goal['enabled'],criteria=criteria,depends_on=dependencies,completed=completed))
    graph={goal['id']:goal['depends_on'] for goal in clean}
    visited=set()
    def visit(identifier,path):
        if identifier in visited:return
        if identifier not in graph:raise ValueError('Unknown goal dependency')
        if identifier in path:raise ValueError('Goal dependencies contain a cycle')
        for dependency in graph[identifier]:visit(dependency,path|{identifier})
        visited.add(identifier)
    for identifier in graph:visit(identifier,set())
    return dict(revision=revision,enabled=data['enabled'],idle_seconds=data['idle_seconds'],daily_runs=data['daily_runs'],
                budgets={key:budgets[key] for key in ('runtime_seconds','model_calls','storage_bytes','workers')},goals=clean)


def load(root,plan):
    path=Path(root)/'autonomy-settings.json'
    if path.is_symlink():raise ValueError('Autonomy settings must not be a symlink')
    if not path.exists():return defaults(plan)
    with path.open('rb') as stream:raw=stream.read(65537)
    if len(raw)>65536:raise ValueError('Autonomy settings too large')
    return validate(json.loads(raw),plan)


def save(root,data,plan):
    clean=validate(data,plan)
    with _settings_lock(root) as root:
        current=load(root,plan)
        if clean['revision']!=current['revision']:
            raise SettingsConflict('Settings changed elsewhere. Your edits were not saved; reload and merge before saving again.')
        if current['revision']>=MAX_REVISION:raise ValueError('Settings revision exhausted; owner inspection required')
        clean['revision']+=1
        private_json(root/'autonomy-settings.json',clean)
    return clean


def ensure_defaults(root,plan):
    """Persist initial policy without overwriting a concurrent owner's save."""
    with _settings_lock(root) as root:
        current=load(root,plan)
        if not (root/'autonomy-settings.json').exists():
            private_json(root/'autonomy-settings.json',current)
        return current


def goal_plan(plan,settings):
    """Map owner goals to existing task scopes, never arbitrary shell commands."""
    tasks={task_id(task):task for task in plan['tasks']}
    selected=[]
    complete={goal['id'] for goal in settings['goals'] if goal.get('completed')}
    for goal in sorted(settings['goals'],key=lambda item:-item['priority']):
        if not goal['enabled'] or goal.get('completed') or not set(goal.get('depends_on',[]))<=complete:continue
        task=tasks.get(goal['task_id'])
        if task:
            selected.append(dict(task,goal=goal['text']+('\nOwner acceptance criteria: '+goal['criteria'] if goal.get('criteria') else ''),
                                 owner_goal=goal['id'],owner_priority=goal['priority'],configured_task_id=task_id(task),
                                 acceptance_criteria=goal.get('criteria','')))
    return dict(plan,tasks=selected,_policy=settings['budgets'])
