"""Bounded, read-only experiment memory and evidence-based daily briefings."""
from datetime import datetime, timezone
import json
import math
from pathlib import Path

from autonomy_skills import public_decision
from improvement_planner import read_history


def search(root, query='', limit=20):
    """Search recorded goals/outcomes, not source, prompts, or conversation text."""
    if not isinstance(query, str) or len(query) > 200:
        raise ValueError('Search must be text up to 200 characters')
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError('Search limit must be 1–100')
    words = query.casefold().split()
    results = []
    for row in read_history(root):
        summary = {key: row[key] for key in
                   ('day', 'started', 'finished', 'owner_goal', 'task_id', 'goal', 'state',
                    'changed', 'comparison', 'deployment','implementation_plan','approach_digest') if key in row}
        decision=public_decision(row.get('decision'))
        if decision:
            summary['decision']=decision
        if isinstance(row.get('stop_reason'),str):
            summary['stop_reason'] = row['stop_reason'][:60]
        if row.get('state') in ('yielded','paused') and isinstance(row.get('message'),str):
            summary['message'] = row['message'][:300]
        text = json.dumps(summary, ensure_ascii=False).casefold()
        if all(word in text for word in words):
            results.append(summary)
            if len(results) >= limit:
                break
    return results


def briefing(root, day=None):
    day = day or datetime.now(timezone.utc).date().isoformat()
    history = read_history(root)
    from autonomy_store import Store
    from worker_monitor import snapshot,monitor_status
    from growth_benchmark import status
    from autonomy_proposals import public
    store=Store(root,readonly=True)
    reviews={row['id']:row for row in store.rows('owner-review',100) if row.get('decision') in ('accepted','rejected')}
    def experiment_identifier(row):
        value=row.get('experiment_id')
        return value if isinstance(value,str) and value else Path(str(row.get('workspace',''))).parent.name
    def unresolved(row):
        return experiment_identifier(row) not in reviews
    today = [row for row in history if row['day'] == day]
    goals = {}
    for row in history:
        identifier = row.get('owner_goal')
        if not identifier:
            continue
        progress = goals.setdefault(identifier, dict(attempts=0, latest_state=row.get('state'),
                                                    latest_day=row['day'], candidates=0))
        progress['attempts'] += 1
        candidate = row.get('state') == 'awaiting_review' or (row.get('state') in ('needs_permission','review_changes_requested')
                                                               and bool(row.get('changed')))
        progress['candidates'] += candidate and unresolved(row)
    counts = {}
    for row in today:
        state = row.get('state', 'unknown')
        counts[state] = counts.get(state, 0)+1
    approvals = [dict(day=row['day'],experiment_id=experiment_identifier(row), goal=row.get('goal'), state=row.get('state'),
                      changed=row.get('changed', [])) for row in history
                 if row.get('state') in ('awaiting_review', 'needs_permission','review_changes_requested') and unresolved(row)]
    seconds = sum(max(0, row.get('baseline_seconds', 0))+max(0, row.get('candidate_total_seconds', 0))
                  for row in today
                  if type(row.get('baseline_seconds', 0)) in (int, float)
                  and type(row.get('candidate_total_seconds', 0)) in (int, float))
    priorities=[]
    try:
        with (Path(root)/'backlog.json').open('rb') as stream:raw=stream.read(1048577)
        if len(raw)<=1048576:
            backlog=json.loads(raw)
            for item in backlog.get('tasks',[])[:10]:
                if not isinstance(item,dict):continue
                row={key:item[key] for key in ('task_id','goal','score','reasons','blocked','task_kind','model','model_error') if key in item}
                for key,limit in (('task_kind',60),('model',200),('model_error',300)):
                    if key in row:
                        if not isinstance(row[key],str):row.pop(key)
                        else:row[key]=row[key][:limit]
                priorities.append(row)
    except (OSError,ValueError,TypeError,AttributeError):
        pass
    return dict(day=day, experiments=len(today), outcomes=counts, goals=goals,
                pending_review=approvals[:30], recorded_test_seconds=seconds,
                resource_reservations=store.get('budget',day) or {},
                monitor=monitor_status(root), workers=snapshot(store), regression_tasks=store.rows('regression',30),
                unresolved_jobs=store.pending_dispatches(limit=100),
                owner_reviews=list(reviews.values())[:30],
                proposals=[public(row) for row in store.rows('proposal',30)], growth=status(root),
                scheduled_maintenance=store.rows('maintenance',30),
                resource_note='Test wall time plus conservative daily operation-time/model-call reservations. Storage is checked between operations; not CPU-time accounting or a filesystem quota.',
                evidence_note='Bounded to the latest 100 readable reports. Attempts and passing tests do not establish goal completion.',
                next_priorities=priorities,
                priority_guidance='Review pending candidates; investigate recorded failures before repeating unchanged approaches. Priority list is the last planner snapshot, not a fresh admission decision.',
                deployment='requires human approval')


def scheduler_status(root):
    try:
        path = Path(root)/'idle-scheduler.json'
        if path.is_symlink():
            raise ValueError('Scheduler status must not be a symlink')
        with path.open('rb') as stream:
            raw = stream.read(8193)
        if len(raw) > 8192:
            raise ValueError('Oversized scheduler status')
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError('Invalid scheduler status')
        fields = ('day', 'state', 'runs', 'launched', 'last_exit_code', 'last_exit_state', 'finished',
                  'message', 'retry_after', 'last_launch_error', 'budget_invalid')
        result = {key:data[key] for key in fields if key in data}
        for key, limit in (('day',10),('state',60),('last_exit_state',60),('message',300),('last_launch_error',300)):
            if key in result:
                if not isinstance(result[key], str):
                    result.pop(key)
                else:
                    result[key] = result[key][:limit]
        for key in ('runs','last_exit_code'):
            if key in result and (type(result[key]) is not int or (key == 'runs' and result[key] < 0)):
                result.pop(key)
        for key in ('launched','finished','retry_after'):
            if key in result and (type(result[key]) not in (int,float) or not math.isfinite(result[key])):
                result.pop(key)
        if 'budget_invalid' in result and type(result['budget_invalid']) is not bool:
            result.pop('budget_invalid')
        return result
    except FileNotFoundError:
        return dict(state='not_started')
    except (OSError, ValueError, TypeError):
        return dict(state='unavailable', message='Idle scheduler status is unreadable; inspect local state.')
